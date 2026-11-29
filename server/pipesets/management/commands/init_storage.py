from botocore.exceptions import ClientError
from django.conf import settings
from django.core.management.base import BaseCommand

from pipesets.storage import storage_client


class Command(BaseCommand):
    help = "Create the private sample bucket and configure upload notifications."

    def handle(self, *args, **options):
        client = storage_client()

        try:
            client.head_bucket(Bucket=settings.STORAGE_BUCKET)
        except ClientError as exc:
            if exc.response["Error"]["Code"] not in {"404", "NoSuchBucket"}:
                raise

            client.create_bucket(Bucket=settings.STORAGE_BUCKET)

        configuration = client.get_bucket_notification_configuration(
            Bucket=settings.STORAGE_BUCKET
        )
        queues = [
            rule
            for rule in configuration.get("QueueConfigurations", [])
            if rule.get("Id") != "template-sample-uploads"
        ]
        queues.append(
            {
                "Id": "template-sample-uploads",
                "QueueArn": f"arn:rustfs:sqs:{settings.STORAGE_REGION}:primary:webhook",
                "Events": ["s3:ObjectCreated:*"],
            }
        )
        client.put_bucket_notification_configuration(
            Bucket=settings.STORAGE_BUCKET,
            NotificationConfiguration={"QueueConfigurations": queues},
        )
