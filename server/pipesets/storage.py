import boto3
from botocore.config import Config
from django.conf import settings


def storage_client(*, public=False):
    return boto3.client(
        "s3",
        endpoint_url=settings.STORAGE_PUBLIC_ENDPOINT
        if public
        else settings.STORAGE_ENDPOINT,
        aws_access_key_id=settings.STORAGE_ACCESS_KEY,
        aws_secret_access_key=settings.STORAGE_SECRET_KEY,
        region_name=settings.STORAGE_REGION,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
