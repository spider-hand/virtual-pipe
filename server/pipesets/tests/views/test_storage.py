from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from urllib.parse import quote_plus
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from botocore.stub import Stubber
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
    # Observe the committed template state when analysis is published.
    def verify_committed(*, args, retry):
        assert not connection.in_atomic_block
        assert args == [str(template.id)]
        assert retry is False
        assert Template.objects.get(pk=template.id).status == "queued"

    publish.side_effect = verify_committed

    # Send the storage upload notification.
    response = post_records(client, event_record(template.id))

    # Verify: The notification is accepted and analysis is queued once after the state is committed.
    assert response.status_code == 204
    publish.assert_called_once()
    storage.get_paginator.return_value.paginate.assert_called_once_with(
        Bucket="template-samples", Prefix=f"{template.id}/"
    )


@pytest.mark.parametrize(
    "count",
    [
        pytest.param(0, id="no-uploads-do-not-queue"),
        pytest.param(1, id="incomplete-uploads-do-not-queue"),
        pytest.param(3, id="excess-uploads-do-not-queue"),
    ],
)
def test_upload_count_must_match_the_expected_count(
    client, template, storage, publish, count
):
    # Return a storage listing whose file count differs from the expected two uploads.
    storage.get_paginator.return_value.paginate.return_value = [
        {"Contents": [{"Key": f"{template.id}/{i}.csv"} for i in range(count)]}
    ]

    # Send the storage upload notification.
    response = post_records(client, event_record(template.id))

    # Verify: The notification is accepted but the template remains uploading and no job is queued.
    assert response.status_code == 204
    template.refresh_from_db()
    assert template.status == "uploading"
    publish.assert_not_called()


@pytest.mark.parametrize(
    "filename",
    [
        pytest.param("管路.csv", id="encoded-japanese-name-is-decoded"),
        pytest.param("sample file.csv", id="encoded-space-is-decoded"),
        pytest.param("a+b.csv", id="literal-plus-is-preserved"),
    ],
)
def test_encoded_filenames_identify_the_template(
    client, template, storage, publish, filename
):
    # Notify the completed-upload template using the selected encoded filename.
    response = post_records(client, event_record(template.id, filename))

    # Verify: The encoded filename resolves to the template and queues its analysis job.
    assert response.status_code == 204
    publish.assert_called_once_with(args=[str(template.id)], retry=False)


def test_repeated_and_out_of_order_notifications_queue_only_once(
    client, template, storage, publish
):
    # Prepare duplicate notifications in a different order from the uploaded files.
    records = [
        event_record(template.id, name) for name in ["b.parquet", "a.csv", "b.parquet"]
    ]

    # Send the storage upload notification.
    response = post_records(client, *records)

    # Verify: The notifications are accepted and exactly one analysis job is queued.
    assert response.status_code == 204

    # Send the storage upload notification.
    response = post_records(client, *reversed(records))

    # Verify that replayed notifications succeed without queuing another job.
    assert response.status_code == 204
    publish.assert_called_once_with(args=[str(template.id)], retry=False)


def test_simultaneous_notifications_queue_only_once(client, template, storage, publish):
    # Synchronize two authenticated notification requests on separate database connections.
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

    # Send two upload notifications at the same time.
    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(lambda _: notify(), range(2)))

    # Verify: Both requests succeed and only one analysis job is queued.
    assert statuses == [204, 204]
    publish.assert_called_once_with(args=[str(template.id)], retry=False)


def test_uploaded_files_are_counted_across_pages_without_folder_markers(
    client, template, publish
):
    # Return two pages of uploaded files including a folder marker.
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
            # Send the storage upload notification.
            response = post_records(client, event_record(template.id))

            # Verify: All listing pages are consumed and the completed upload queues analysis once.
            assert response.status_code == 204

        stubber.assert_no_pending_responses()

    publish.assert_called_once()


@pytest.mark.parametrize(
    "authorization",
    [
        pytest.param(None, id="missing-token-is-rejected"),
        pytest.param("Bearer wrong", id="wrong-token-is-rejected"),
        pytest.param("Basic test-token", id="wrong-auth-scheme-is-rejected"),
    ],
)
def test_invalid_webhook_credentials_are_rejected(
    client, template, publish, authorization
):
    # Replace the webhook credentials with the selected invalid authorization.
    client.credentials(
        **({"HTTP_AUTHORIZATION": authorization} if authorization else {})
    )

    # Send the storage upload notification.
    response = post_records(client, event_record(template.id))

    # Verify: The webhook returns 401 and queues no job.
    assert response.status_code == 401
    publish.assert_not_called()


def test_webhooks_are_rejected_when_the_shared_token_is_not_configured(
    client, settings, template, publish
):
    # Remove the shared webhook token from server settings.
    settings.STORAGE_WEBHOOK_TOKEN = ""

    # Send the storage upload notification.
    response = post_records(client, event_record(template.id))

    # Verify: The webhook returns 401 and queues no job.
    assert response.status_code == 401
    publish.assert_not_called()


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({}, id="missing-records-is-rejected"),
        pytest.param({"Records": []}, id="empty-records-is-rejected"),
        pytest.param({"Records": "invalid"}, id="nonarray-records-is-rejected"),
        pytest.param({"Records": [{}]}, id="missing-event-fields-is-rejected"),
        pytest.param(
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
            id="nonstring-object-key-is-rejected",
        ),
    ],
)
def test_malformed_event_payloads_are_rejected(client, publish, payload):
    # Submit the malformed storage event payload.
    response = client.post("/api/storage/events/", payload, format="json")

    # Verify: The webhook returns 400 and queues no job.
    assert response.status_code == 400
    publish.assert_not_called()


@pytest.mark.parametrize(
    "kind",
    [
        pytest.param("deleted", id="deletion-does-not-trigger-analysis"),
        pytest.param("other-bucket", id="other-bucket-is-ignored"),
        pytest.param("unknown-template", id="missing-template-is-ignored"),
        pytest.param("invalid-prefix", id="malformed-template-id-is-ignored"),
        pytest.param("folder", id="folder-marker-is-ignored"),
        pytest.param("nested-key", id="nested-object-is-ignored"),
        pytest.param("no-prefix", id="unprefixed-object-is-ignored"),
    ],
)
def test_unrelated_events_are_ignored(client, template, storage, publish, kind):
    # Change an upload notification so it no longer identifies a relevant sample upload.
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

    # Send the storage upload notification.
    response = post_records(client, record)

    # Verify: The webhook accepts the irrelevant event without listing storage or queuing analysis.
    assert response.status_code == 204
    storage.get_paginator.assert_not_called()
    publish.assert_not_called()


@pytest.mark.parametrize(
    "status",
    [
        pytest.param("queued", id="queued-template-is-not-requeued"),
        pytest.param("failed", id="failed-template-is-not-requeued"),
    ],
)
def test_processed_templates_do_not_queue_again(
    client, template, storage, publish, status
):
    # Move the template out of its uploading state.
    template.status = status
    template.save()

    # Send the storage upload notification.
    response = post_records(client, event_record(template.id))

    # Verify: The webhook accepts the notification without listing storage or queuing another job.
    assert response.status_code == 204
    storage.get_paginator.assert_not_called()
    publish.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(
            EndpointConnectionError(endpoint_url="http://rustfs:9000"),
            id="unreachable-storage-keeps-uploading",
        ),
        pytest.param(
            ClientError({"Error": {"Code": "AccessDenied"}}, "ListObjectsV2"),
            id="denied-storage-access-keeps-uploading",
        ),
    ],
)
def test_storage_failure_preserves_uploading_state(
    client, template, storage, publish, error
):
    # Make the storage listing raise the selected connection or access error.
    storage.get_paginator.return_value.paginate.side_effect = error

    # Send the storage upload notification.
    response = post_records(client, event_record(template.id))

    # Verify: The webhook returns 503 while the template remains uploading and no job is queued.
    assert response.status_code == 503
    template.refresh_from_db()
    assert template.status == "uploading"
    publish.assert_not_called()


def test_queue_failure_is_saved_and_repeated_notifications_do_not_retry(
    client, template, storage, publish
):
    # Make publishing the analysis job fail.
    publish.side_effect = OperationalError("unavailable")

    # Send the storage upload notification.
    response = post_records(client, event_record(template.id))

    # Verify: The queue failure is saved on the template without publishing a second job.
    assert response.status_code == 503
    template.refresh_from_db()
    assert template.status == "failed"
    assert template.failure_reason == "The analysis queue is unavailable."

    # Send the storage upload notification.
    response = post_records(client, event_record(template.id))

    # Verify that replaying the event does not retry publication.
    assert response.status_code == 204
    publish.assert_called_once()


def test_multiple_templates_are_processed_independently(
    client, template, storage, publish
):
    # Prepare two templates and fail publication only for the first.
    other = Template.objects.create(name="Other", file_count=2)
    publish.side_effect = [OperationalError("unavailable"), None]

    # Send the storage upload notification.
    response = post_records(client, event_record(template.id), event_record(other.id))

    # Verify: The batch reports failure while one template fails and the other is queued.
    assert response.status_code == 503
    assert sorted(Template.objects.values_list("status", flat=True)) == [
        "failed",
        "queued",
    ]
    assert publish.call_count == 2
