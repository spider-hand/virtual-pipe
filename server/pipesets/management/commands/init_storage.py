from botocore.exceptions import ClientError
from django.conf import settings
from django.core.management.base import BaseCommand

from pipesets.storage import storage_client


class Command(BaseCommand):
    help = "Create the private sample bucket if it does not exist."

    def handle(self, *args, **options):
        client = storage_client()

        try:
            client.head_bucket(Bucket=settings.STORAGE_BUCKET)
        except ClientError as exc:
            if exc.response["Error"]["Code"] not in {"404", "NoSuchBucket"}:
                raise

            client.create_bucket(Bucket=settings.STORAGE_BUCKET)
