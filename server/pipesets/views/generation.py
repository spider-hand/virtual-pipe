import logging
from uuid import UUID

from django.db import transaction
from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from kombu.exceptions import OperationalError
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from pipesets.dataset_export import ExportError, build_generation_archive
from pipesets.models import Generation
from pipesets.serializers.generation import (
    GenerationCreateSerializer,
    GenerationStatusSerializer,
)
from pipesets.tasks.generation import generate_dataset

logger = logging.getLogger(__name__)


@extend_schema(
    operation_id="createGeneration",
    tags=["generations"],
    request=GenerationCreateSerializer,
    responses={
        201: GenerationStatusSerializer,
        400: OpenApiResponse(description="Invalid template or area selection."),
        503: OpenApiResponse(description="Generation queue unavailable."),
    },
)
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def generations(request):
    serializer = GenerationCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    with transaction.atomic(durable=True):
        generation = Generation(
            template=data["template_id"],
            district_id=data.get("district_id", ""),
            prefecture_id=data.get("prefecture_id", ""),
        )
        generation.save()

    try:
        generate_dataset.apply_async(args=[str(generation.id)], retry=False)
    except OperationalError:
        logger.exception("Could not queue generation %s", generation.id)
        Generation.objects.filter(
            pk=generation.id, status=Generation.Status.QUEUED
        ).update(
            status=Generation.Status.FAILED,
            failure_reason="The generation queue is unavailable.",
        )
        return Response({"detail": "Generation queue unavailable."}, status=503)

    return Response(GenerationStatusSerializer(generation).data, status=201)


@extend_schema(
    operation_id="getGenerationStatus",
    tags=["generations"],
    parameters=[OpenApiParameter("id", UUID, location=OpenApiParameter.PATH)],
    responses={
        200: GenerationStatusSerializer,
        404: OpenApiResponse(description="Generation not found."),
    },
)
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def get_generation_status(request, id):
    generation = (
        Generation.objects.filter(pk=id)
        .values("id", "status", "failure_reason")
        .first()
    )
    if generation is None:
        return Response({"detail": "Generation not found."}, status=404)

    return Response(GenerationStatusSerializer(generation).data)


@extend_schema(
    operation_id="exportGeneration",
    tags=["generations"],
    parameters=[
        OpenApiParameter(
            "id",
            UUID,
            location=OpenApiParameter.PATH,
            description="Generation identifier.",
        ),
    ],
    responses={
        (200, "application/zip"): OpenApiTypes.BINARY,
        404: OpenApiResponse(description="Generation not found."),
        409: OpenApiResponse(description="Generation has not succeeded."),
        422: OpenApiResponse(description="Saved data cannot be exported."),
    },
)
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def export_generation(request, id):
    generation = Generation.objects.select_related("template").filter(pk=id).first()
    if generation is None:
        return Response({"detail": "Generation not found."}, status=404)

    if generation.status != Generation.Status.SUCCEEDED:
        return Response({"detail": "Generation has not succeeded."}, status=409)

    try:
        archive = build_generation_archive(generation)
    except ExportError as error:
        return Response({"detail": str(error)}, status=422)

    response = FileResponse(
        archive,
        as_attachment=True,
        filename=f"generation-{generation.id}.zip",
        content_type="application/zip",
    )
    response["Cache-Control"] = "no-store"
    return response
