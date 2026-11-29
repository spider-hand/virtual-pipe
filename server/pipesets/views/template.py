import logging
from uuid import UUID

from botocore.exceptions import BotoCoreError
from django.conf import settings
from django.db import transaction
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from pipesets.models.template import Template
from pipesets.serializers.template import (
    TemplateCreatedSerializer,
    TemplateCreateSerializer,
    TemplateListQuerySerializer,
    TemplateSerializer,
    TemplateStatusSerializer,
)
from pipesets.storage import storage_client

logger = logging.getLogger(__name__)


@extend_schema(
    methods=["GET"],
    operation_id="listTemplates",
    tags=["templates"],
    parameters=[TemplateListQuerySerializer],
    responses={
        200: TemplateSerializer(many=True),
        400: OpenApiResponse(description="Invalid or repeated status filter."),
    },
)
@extend_schema(
    methods=["POST"],
    operation_id="createTemplate",
    tags=["templates"],
    request=TemplateCreateSerializer,
    responses={
        201: TemplateCreatedSerializer,
        400: OpenApiResponse(description="Invalid template name or sample filenames."),
        503: OpenApiResponse(description="Upload URL signing is unavailable."),
    },
)
@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def templates(request):
    if request.method == "GET":
        if len(request.query_params.getlist("status")) > 1:
            raise ValidationError({"status": "Provide a single status value."})

        query = TemplateListQuerySerializer(data=request.query_params.dict())
        query.is_valid(raise_exception=True)

        templates = Template.objects.defer("analysis_metadata").order_by("name", "id")
        if "status" in query.validated_data:
            templates = templates.filter(status=query.validated_data["status"])

        return Response(TemplateSerializer(templates, many=True).data)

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


@extend_schema(
    operation_id="getTemplateStatus",
    tags=["templates"],
    parameters=[
        OpenApiParameter(
            "id",
            UUID,
            location=OpenApiParameter.PATH,
            description="The submitted template ID.",
        )
    ],
    responses={
        200: TemplateStatusSerializer,
        404: OpenApiResponse(description="Template not found."),
    },
)
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def get_template_status(request, id):
    template = (
        Template.objects.filter(pk=id).values("id", "status", "failure_reason").first()
    )
    if template is None:
        return Response({"detail": "Template not found."}, status=404)

    if not template["failure_reason"]:
        del template["failure_reason"]

    return Response(TemplateStatusSerializer(template).data)
