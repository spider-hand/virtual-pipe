import logging

from botocore.exceptions import BotoCoreError
from django.conf import settings
from django.db import transaction
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from pipesets.models.template import Template
from pipesets.serializers.template import (
    TemplateCreatedSerializer,
    TemplateCreateSerializer,
)
from pipesets.storage import storage_client

logger = logging.getLogger(__name__)


@extend_schema(
    operation_id="createTemplate",
    tags=["templates"],
    request=TemplateCreateSerializer,
    responses={
        201: TemplateCreatedSerializer,
        400: OpenApiResponse(description="Invalid template name or sample filenames."),
        503: OpenApiResponse(description="Upload URL signing is unavailable."),
    },
)
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def templates(request):
    serializer = TemplateCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    filenames = serializer.validated_data["filenames"]

    try:
        with transaction.atomic():
            template = Template.objects.create(
                name=serializer.validated_data["name"], file_count=len(filenames)
            )
            client = storage_client(public=True)
            uploads = [
                {
                    "filename": filename,
                    "url": client.generate_presigned_url(
                        "put_object",
                        Params={
                            "Bucket": settings.STORAGE_BUCKET,
                            "Key": f"{template.id}/{filename}",
                        },
                        ExpiresIn=settings.STORAGE_UPLOAD_URL_TTL,
                        HttpMethod="PUT",
                    ),
                }
                for filename in filenames
            ]
    except BotoCoreError:
        logger.exception("Could not sign sample upload URLs")
        return Response({"detail": "Upload URL signing is unavailable."}, status=503)

    return Response(
        TemplateCreatedSerializer(
            {
                "id": template.id,
                "name": template.name,
                "status": template.status,
                "file_count": template.file_count,
                "expires_in": settings.STORAGE_UPLOAD_URL_TTL,
                "uploads": uploads,
            }
        ).data,
        status=201,
    )
