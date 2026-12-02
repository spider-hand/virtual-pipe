import logging
from uuid import UUID

import duckdb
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

from pipesets.dataset_export import (
    ExportError,
    build_generation_archive,
    build_generation_preview,
)
from pipesets.district_catalog import get_generation_areas
from pipesets.models import Generation
from pipesets.serializers.generation import (
    GenerationCreateSerializer,
    GenerationListSerializer,
    GenerationPreviewSerializer,
    GenerationStatusSerializer,
)
from pipesets.tasks.generation import generate_dataset

logger = logging.getLogger(__name__)


@extend_schema(
    methods=["GET"],
    operation_id="listGenerations",
    description="List successful datasets, newest first, with area metadata and spatial filenames.",
    tags=["generations"],
    responses={200: GenerationListSerializer(many=True)},
)
@extend_schema(
    methods=["POST"],
    operation_id="createGeneration",
    tags=["generations"],
    request=GenerationCreateSerializer,
    responses={
        201: GenerationStatusSerializer,
        400: OpenApiResponse(
            description="Invalid dataset name, template, or area selection."
        ),
        503: OpenApiResponse(description="Generation queue unavailable."),
    },
)
@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def generations(request):
    if request.method == "GET":
        records = list(
            Generation.objects.filter(status=Generation.Status.SUCCEEDED)
            .values(
                "id",
                "name",
                "created_at",
                "district_id",
                "prefecture_id",
                "template__definition",
            )
            .order_by("-created_at", "id")
        )
        try:
            areas = (
                get_generation_areas(
                    {
                        record["district_id"]
                        for record in records
                        if record["district_id"]
                    },
                    {
                        record["prefecture_id"]
                        for record in records
                        if record["prefecture_id"]
                    },
                )
                if records
                else {}
            )
        except OSError, duckdb.Error:
            logger.exception("Could not load generation areas")
            areas = {}

        for record in records:
            record["area"] = areas.get(record["district_id"] or record["prefecture_id"])
            definition = record.pop("template__definition") or {}
            record["files"] = [
                file["filename"]
                for file in definition.get("files", [])
                if any(
                    column.get("rule", {}).get("kind") == "geometry"
                    for column in file.get("columns", [])
                )
            ]

        return Response(GenerationListSerializer(records, many=True).data)

    serializer = GenerationCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    with transaction.atomic(durable=True):
        generation = Generation(
            name=data["name"],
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
    description="Export all generated files. Numeric values are rounded to the source Parquet column precision when necessary, with a warning logged for each rounded value.",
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
        filename=f"{generation.name}.zip",
        content_type="application/zip",
    )
    response["Cache-Control"] = "no-store"
    return response


@extend_schema(
    operation_id="getGenerationPreview",
    description="Return all output files with ordered columns and up to five rows in export order. Values are export-formatted text or null; binary values use 0x-prefixed hexadecimal.",
    tags=["generations"],
    parameters=[OpenApiParameter("id", UUID, location=OpenApiParameter.PATH)],
    responses={
        200: GenerationPreviewSerializer,
        404: OpenApiResponse(description="Generation not found."),
        409: OpenApiResponse(description="Generation has not succeeded."),
        422: OpenApiResponse(description="Saved data cannot be previewed."),
    },
)
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def get_generation_preview(request, id):
    generation = Generation.objects.select_related("template").filter(pk=id).first()
    if generation is None:
        return Response({"detail": "Generation not found."}, status=404)

    if generation.status != Generation.Status.SUCCEEDED:
        return Response({"detail": "Generation has not succeeded."}, status=409)

    try:
        preview = build_generation_preview(generation)
    except ExportError as error:
        return Response({"detail": str(error)}, status=422)

    response = Response(GenerationPreviewSerializer(preview).data)
    response["Cache-Control"] = "no-store"
    return response
