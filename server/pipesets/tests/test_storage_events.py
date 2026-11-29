from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock, patch
from urllib.parse import quote_plus
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from botocore.stub import Stubber
from django.core.management import call_command
from django.db import connection, connections
from kombu.exceptions import OperationalError
from rest_framework.test import APIClient

from pipesets.models import Template
from pipesets.storage import storage_client

pytestmark = pytest.mark.django_db(transaction=True)


def event_record(template_id, filename="sample.csv", **overrides):
    return {
        "eventName": "s3:ObjectCreated:Put",
        "s3": {
            "bucket": {"name": "template-samples"},
            "object": {"key": quote_plus(f"{template_id}/{filename}")},
        },
        **overrides,
    }


@pytest.fixture
def client(settings):
    settings.STORAGE_WEBHOOK_TOKEN = "test-token"
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer test-token")
    return client


@pytest.fixture
def template():
    return Template.objects.create(name="Samples", file_count=2)


@pytest.fixture
def storage(template):
    with patch("pipesets.views.storage.storage_client") as factory:
        client = factory.return_value
        client.get_paginator.return_value.paginate.return_value = [
            {
                "Contents": [
                    {"Key": f"{template.id}/{name}", "Size": 0}
                    for name in ["a.csv", "b.parquet"]
                ]
            }
        ]
        yield client


@pytest.fixture
def publish():
    with patch("pipesets.views.storage.analyze_template.apply_async") as publish:
        yield publish


def post_records(client, *records):
    return client.post(
        "/api/storage/events/", {"Records": list(records)}, format="json"
    )


def test_all_uploaded_files_queue_analysis_after_the_state_is_committed(
    client, template, storage, publish
):
    def verify_committed(*, args, retry):
        assert not connection.in_atomic_block
        assert args == [str(template.id)]
        assert retry is False
        assert Template.objects.get(pk=template.id).status == "queued"

    publish.side_effect = verify_committed
    response = post_records(client, event_record(template.id))

    assert response.status_code == 204
    publish.assert_called_once()
    storage.get_paginator.return_value.paginate.assert_called_once_with(
        Bucket="template-samples", Prefix=f"{template.id}/"
    )


@pytest.mark.parametrize("count", [0, 1, 3])
def test_upload_count_must_match_the_expected_count(
    client, template, storage, publish, count
):
    storage.get_paginator.return_value.paginate.return_value = [
        {"Contents": [{"Key": f"{template.id}/{i}.csv"} for i in range(count)]}
    ]

    assert post_records(client, event_record(template.id)).status_code == 204
    template.refresh_from_db()
    assert template.status == "uploading"
    publish.assert_not_called()


@pytest.mark.parametrize("filename", ["管路.csv", "sample file.csv", "a+b.csv"])
def test_encoded_filenames_identify_the_template(
    client, template, storage, publish, filename
):
    assert post_records(client, event_record(template.id, filename)).status_code == 204
    publish.assert_called_once_with(args=[str(template.id)], retry=False)


def test_repeated_and_out_of_order_notifications_queue_only_once(
    client, template, storage, publish
):
    records = [
        event_record(template.id, name) for name in ["b.parquet", "a.csv", "b.parquet"]
    ]

    assert post_records(client, *records).status_code == 204
    assert post_records(client, *reversed(records)).status_code == 204
    publish.assert_called_once_with(args=[str(template.id)], retry=False)


def test_simultaneous_notifications_queue_only_once(client, template, storage, publish):
    barrier = Barrier(2)

    def notify():
        try:
            concurrent_client = APIClient()
            concurrent_client.credentials(HTTP_AUTHORIZATION="Bearer test-token")
            barrier.wait(timeout=10)
            return post_records(
                concurrent_client, event_record(template.id)
            ).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert list(executor.map(lambda _: notify(), range(2))) == [204, 204]

    publish.assert_called_once_with(args=[str(template.id)], retry=False)


def test_uploaded_files_are_counted_across_pages_without_folder_markers(
    client, template, publish
):
    s3 = storage_client()
    prefix = f"{template.id}/"
    with Stubber(s3) as stubber:
        stubber.add_response(
            "list_objects_v2",
            {
                "Contents": [{"Key": prefix}, {"Key": prefix + "a.csv", "Size": 0}],
                "IsTruncated": True,
                "NextContinuationToken": "next",
            },
            {"Bucket": "template-samples", "Prefix": prefix},
        )
        stubber.add_response(
            "list_objects_v2",
            {
                "Contents": [{"Key": prefix + "b.parquet", "Size": 0}],
                "IsTruncated": False,
            },
            {
                "Bucket": "template-samples",
                "Prefix": prefix,
                "ContinuationToken": "next",
            },
        )
        with patch("pipesets.views.storage.storage_client", return_value=s3):
            assert post_records(client, event_record(template.id)).status_code == 204

        stubber.assert_no_pending_responses()

    publish.assert_called_once()


@pytest.mark.parametrize("authorization", [None, "Bearer wrong", "Basic test-token"])
def test_invalid_webhook_credentials_are_rejected(
    client, template, publish, authorization
):
    client.credentials(
        **({"HTTP_AUTHORIZATION": authorization} if authorization else {})
    )

    assert post_records(client, event_record(template.id)).status_code == 401
    publish.assert_not_called()


def test_webhooks_are_rejected_when_the_shared_token_is_not_configured(
    client, settings, template, publish
):
    settings.STORAGE_WEBHOOK_TOKEN = ""

    assert post_records(client, event_record(template.id)).status_code == 401
    publish.assert_not_called()


@pytest.mark.parametrize(
    "payload",
    [
        {"Records": []},
        {"Records": "invalid"},
        {"Records": [{}]},
        {
            "Records": [
                {
                    "eventName": "s3:ObjectCreated:Put",
                    "s3": {
                        "bucket": {"name": "template-samples"},
                        "object": {"key": 123},
                    },
                }
            ]
        },
    ],
)
def test_malformed_event_payloads_are_rejected(client, publish, payload):
    assert (
        client.post("/api/storage/events/", payload, format="json").status_code == 400
    )
    publish.assert_not_called()


def test_event_payload_requires_records(client, publish):
    assert client.post("/api/storage/events/", {}, format="json").status_code == 400
    publish.assert_not_called()


@pytest.mark.parametrize(
    "kind",
    [
        "deleted",
        "other-bucket",
        "unknown-template",
        "invalid-prefix",
        "folder",
        "nested-key",
        "no-prefix",
    ],
)
def test_unrelated_events_are_ignored(client, template, storage, publish, kind):
    record = event_record(template.id)
    if kind == "deleted":
        record["eventName"] = "s3:ObjectRemoved:Delete"
    elif kind == "other-bucket":
        record["s3"]["bucket"]["name"] = "other"
    elif kind == "unknown-template":
        record = event_record(uuid4())
    elif kind == "invalid-prefix":
        record = event_record("not-a-uuid")
    elif kind == "folder":
        record = event_record(template.id, "")
    elif kind == "nested-key":
        record = event_record(template.id, "nested/a.csv")
    else:
        record["s3"]["object"]["key"] = "a.csv"

    assert post_records(client, record).status_code == 204
    storage.get_paginator.assert_not_called()
    publish.assert_not_called()


@pytest.mark.parametrize("status", ["queued", "failed"])
def test_processed_templates_do_not_queue_again(
    client, template, storage, publish, status
):
    template.status = status
    template.save()

    assert post_records(client, event_record(template.id)).status_code == 204
    storage.get_paginator.assert_not_called()
    publish.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [
        EndpointConnectionError(endpoint_url="http://rustfs:9000"),
        ClientError({"Error": {"Code": "AccessDenied"}}, "ListObjectsV2"),
    ],
)
def test_storage_failure_preserves_uploading_state(
    client, template, storage, publish, error
):
    storage.get_paginator.return_value.paginate.side_effect = error

    assert post_records(client, event_record(template.id)).status_code == 503
    template.refresh_from_db()
    assert template.status == "uploading"
    publish.assert_not_called()


def test_queue_failure_is_saved_and_repeated_notifications_do_not_retry(
    client, template, storage, publish
):
    publish.side_effect = OperationalError("unavailable")

    assert post_records(client, event_record(template.id)).status_code == 503
    template.refresh_from_db()
    assert template.status == "failed"
    assert template.failure_reason == "The analysis queue is unavailable."
    assert post_records(client, event_record(template.id)).status_code == 204
    publish.assert_called_once()


def test_multiple_templates_are_processed_independently(
    client, template, storage, publish
):
    other = Template.objects.create(name="Other", file_count=2)
    publish.side_effect = [OperationalError("unavailable"), None]

    assert (
        post_records(
            client, event_record(template.id), event_record(other.id)
        ).status_code
        == 503
    )
    assert sorted(Template.objects.values_list("status", flat=True)) == [
        "failed",
        "queued",
    ]
    assert publish.call_count == 2


@pytest.mark.parametrize("bucket_exists", [True, False])
def test_storage_initialization_keeps_one_upload_rule_on_repeated_runs(bucket_exists):
    client = Mock()
    if not bucket_exists:
        client.head_bucket.side_effect = [
            ClientError({"Error": {"Code": "404"}}, "HeadBucket"),
            None,
        ]

    other_rule = {
        "Id": "other",
        "QueueArn": "arn:rustfs:sqs:us-east-1:other:webhook",
        "Events": ["s3:ObjectRemoved:*"],
    }
    configuration = {"QueueConfigurations": [other_rule]}
    client.get_bucket_notification_configuration.side_effect = lambda **kwargs: (
        configuration
    )

    def save_configuration(**kwargs):
        configuration.update(kwargs["NotificationConfiguration"])

    client.put_bucket_notification_configuration.side_effect = save_configuration
    with patch(
        "pipesets.management.commands.init_storage.storage_client", return_value=client
    ):
        call_command("init_storage")
        call_command("init_storage")

    assert configuration["QueueConfigurations"] == [
        other_rule,
        {
            "Id": "template-sample-uploads",
            "QueueArn": "arn:rustfs:sqs:us-east-1:primary:webhook",
            "Events": ["s3:ObjectCreated:*"],
        },
    ]
    assert client.create_bucket.call_count == (0 if bucket_exists else 1)
