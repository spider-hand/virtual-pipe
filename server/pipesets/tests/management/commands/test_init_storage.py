from unittest.mock import Mock, patch

import pytest
from botocore.exceptions import ClientError
from django.core.management import call_command


@pytest.mark.parametrize(
    "bucket_exists",
    [
        pytest.param(True, id="existing-bucket-is-reused"),
        pytest.param(False, id="missing-bucket-is-created"),
    ],
)
def test_storage_initialization_keeps_one_upload_rule_on_repeated_runs(bucket_exists):
    # Prepare the selected bucket state and preserve an unrelated notification rule.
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
        # Initialize the storage bucket and upload notifications.
        call_command("init_storage")

        # Run storage initialization again to check repeatability.
        call_command("init_storage")

    # Verify: Repeated initialization preserves the unrelated rule and keeps exactly one upload rule.
    assert configuration["QueueConfigurations"] == [
        other_rule,
        {
            "Id": "template-sample-uploads",
            "QueueArn": "arn:rustfs:sqs:us-east-1:primary:webhook",
            "Events": ["s3:ObjectCreated:*"],
        },
    ]
    assert client.create_bucket.call_count == (0 if bucket_exists else 1)
