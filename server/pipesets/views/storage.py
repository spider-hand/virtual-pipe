import logging
from urllib.parse import unquote_plus
from uuid import UUID

from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.db import transaction
from drf_spectacular.utils import OpenApiResponse, extend_schema
from kombu.exceptions import OperationalError
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    parser_classes,
    permission_classes,
)
from rest_framework.parsers import JSONParser
from rest_framework.response import Response

from pipesets.authentication import StorageWebhookAuthentication
from pipesets.models.template import Template
from pipesets.serializers.storage import StorageEventSerializer
from pipesets.storage import storage_client
from pipesets.tasks.template import analyze_template

logger = logging.getLogger(__name__)


@extend_schema(
    operation_id="receiveStorageEvents",
    tags=["storage"],
    request=StorageEventSerializer,
    responses={
        204: OpenApiResponse(description="Events processed or ignored."),
        400: OpenApiResponse(description="Invalid event payload."),
        401: OpenApiResponse(description="Invalid storage webhook token."),
        503: OpenApiResponse(description="Storage or analysis queue unavailable."),
    },
)
@api_view(["POST"])
@authentication_classes([StorageWebhookAuthentication])
@permission_classes([])
@parser_classes([JSONParser])
def storage_events(request):
    serializer = StorageEventSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    template_ids = set()

    for record in serializer.validated_data["Records"]:
        if (
            not record["eventName"].startswith("s3:ObjectCreated:")
            or record["s3"]["bucket"]["name"] != settings.STORAGE_BUCKET
        ):
            continue

        key = unquote_plus(record["s3"]["object"]["key"])
        template_id, separator, filename = key.partition("/")
        if not separator or not filename or "/" in filename:
            continue

        try:
            template_ids.add(UUID(template_id))
        except ValueError:
            continue

    unavailable = False
    for template_id in template_ids:
        try:
            with transaction.atomic(durable=True):
                template = (
                    Template.objects.select_for_update().filter(pk=template_id).first()
                )
                if template is None or template.status != Template.Status.UPLOADING:
                    continue

                pages = (
                    storage_client()
                    .get_paginator("list_objects_v2")
                    .paginate(Bucket=settings.STORAGE_BUCKET, Prefix=f"{template.id}/")
                )
                file_count = sum(
                    1
                    for page in pages
                    for item in page.get("Contents", [])
                    if not item["Key"].endswith("/")
                )
                if file_count != template.file_count:
                    continue

                template.status = Template.Status.QUEUED
                template.save(update_fields=["status"])
        except BotoCoreError, ClientError:
            logger.exception("Could not list uploads for template %s", template_id)
            unavailable = True
            continue

        try:
            analyze_template.apply_async(args=[str(template_id)], retry=False)
        except OperationalError:
            logger.exception("Could not queue analysis for template %s", template_id)
            Template.objects.filter(
                pk=template_id, status=Template.Status.QUEUED
            ).update(
                status=Template.Status.FAILED,
                failure_reason="The analysis queue is unavailable.",
            )
            unavailable = True

    if unavailable:
        return Response(
            {"detail": "Storage or analysis queue unavailable."}, status=503
        )

    return Response(status=204)
