import base64
import csv
import io
import logging
import math
from datetime import date, datetime
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from itertools import batched
from pathlib import PurePosixPath
from tempfile import TemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

import pyarrow as pa
import pyarrow.parquet as pq
from django.contrib.gis.gdal import SpatialReference
from django.contrib.gis.gdal.error import GDALException
from django.contrib.gis.geos.error import GEOSException

from pipesets.dataset_generation import GenerationError, load_definition
from pipesets.models import Entity

BATCH_SIZE = 1000

logger = logging.getLogger(__name__)


class ExportError(ValueError):
    pass


def geometry_value(geometry, rule, spatial_reference):
    if geometry is None:
        return None

    if geometry.geom_type != rule.type or geometry.empty or not geometry.valid:
        raise ValueError("Geometry does not match its definition.")

    geometry = geometry.transform(spatial_reference, clone=True)
    if rule.encoding == "wkt":
        return geometry.wkt

    if rule.encoding == "ewkt":
        if not geometry.srid:
            raise ValueError("EWKT requires an EPSG identifier.")

        return geometry.ewkt

    if rule.encoding == "wkb":
        return bytes(geometry.wkb)

    if rule.encoding == "hex_wkb":
        return bytes(geometry.wkb).hex()

    return geometry.geojson


def attribute_value(value, column):
    if value is None:
        return None

    if column.value_type == "null":
        raise ValueError("Expected null.")

    if column.value_type == "string":
        if not isinstance(value, str):
            raise ValueError("Expected a string.")
    elif column.value_type == "integer":
        if type(value) is not int:
            raise ValueError("Expected an integer.")
    elif column.value_type == "decimal":
        value = Decimal(str(value))
        if not value.is_finite():
            raise ValueError("Expected a finite decimal.")
    elif column.value_type == "boolean":
        if type(value) is not bool:
            raise ValueError("Expected a boolean.")
    elif column.value_type == "date":
        value = date.fromisoformat(value)
    elif column.value_type == "timestamp":
        value = datetime.fromisoformat(value)

    return value


def export_schema(file, source):
    try:
        schema = pa.ipc.read_schema(
            pa.BufferReader(base64.b64decode(source["arrow_ipc_base64"], validate=True))
        )
        if schema.names != [column.name for column in file.columns]:
            raise ValueError("Column order does not match the Arrow schema.")

        for field in schema:
            dtype = field.type
            if not (
                pa.types.is_null(dtype)
                or pa.types.is_string(dtype)
                or pa.types.is_large_string(dtype)
                or pa.types.is_integer(dtype)
                or pa.types.is_floating(dtype)
                or pa.types.is_decimal(dtype)
                or pa.types.is_boolean(dtype)
                or pa.types.is_date(dtype)
                or pa.types.is_timestamp(dtype)
                or pa.types.is_binary(dtype)
                or pa.types.is_large_binary(dtype)
                or pa.types.is_fixed_size_binary(dtype)
            ):
                raise ExportError(
                    f"Unsupported Parquet type for {file.filename}: {field.name} ({dtype})."
                )

        # Sample metadata can contain stale row indexes and geometry bounds.
        return pa.schema([field.with_metadata(None) for field in schema])
    except (KeyError, TypeError, ValueError, pa.ArrowException) as error:
        raise ExportError(
            f"Invalid or unsupported Parquet schema: {file.filename}. {error}"
        ) from error


def parquet_value(value, dtype):
    if value is None:
        return None

    if pa.types.is_string(dtype) or pa.types.is_large_string(dtype):
        if isinstance(value, bytes):
            raise ValueError("Binary geometry requires a binary column.")

        return text_value(value)

    if pa.types.is_floating(dtype) and isinstance(value, Decimal):
        converted = float(value)
        if not math.isfinite(converted):
            raise ValueError("Decimal exceeds the floating-point range.")

        return converted

    if pa.types.is_decimal(dtype) and isinstance(value, Decimal):
        with localcontext() as context:
            context.prec = max(
                dtype.precision,
                len(value.as_tuple().digits),
                value.adjusted() + dtype.scale + 1,
            )
            return value.quantize(
                Decimal(1).scaleb(-dtype.scale), rounding=ROUND_HALF_EVEN
            )

    return value


def text_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"

    if isinstance(value, (date, datetime)):
        return value.isoformat()

    return str(value)


def rows_for_file(generation, file, schema, limit=None):
    references = {}
    for column in file.columns:
        if column.value_type != "geometry":
            continue

        try:
            references[column.name] = SpatialReference(column.rule.crs)
            if schema is None and column.rule.encoding == "wkb":
                raise ValueError("CSV cannot store raw WKB. Use hex_wkb or Parquet.")
        except (ValueError, GDALException) as error:
            raise ExportError(
                f"Cannot export {file.filename}: {column.name}. {error}"
            ) from error

    entities = Entity.objects.filter(
        generation=generation, file=file.filename
    ).order_by("id")
    if limit is not None:
        entities = entities[:limit]

    for entity in entities.iterator(chunk_size=BATCH_SIZE):
        row = []
        for index, column in enumerate(file.columns):
            try:
                value = (
                    geometry_value(
                        entity.geometry, column.rule, references[column.name]
                    )
                    if column.value_type == "geometry"
                    else attribute_value(entity.attributes[column.name], column)
                )
                if value is None and (
                    not column.nullable
                    or (schema is not None and not schema[index].nullable)
                ):
                    raise ValueError("A required value is null.")

                if schema is not None:
                    original = value
                    dtype = schema[index].type
                    value = parquet_value(value, dtype)
                    value = pa.scalar(value, type=dtype).as_py()
                    if (
                        value is not None
                        and pa.types.is_floating(dtype)
                        and not math.isfinite(value)
                    ):
                        raise ValueError("Value exceeds the floating-point range.")

                    if value is not None and (
                        pa.types.is_floating(dtype) or pa.types.is_decimal(dtype)
                    ):
                        comparable = (
                            Decimal(str(value))
                            if isinstance(original, Decimal)
                            else value
                        )
                        if comparable != original:
                            logger.warning(
                                "Rounded numeric value for %s: %s (entity %s) from %s to %s (%s).",
                                file.filename,
                                column.name,
                                entity.id,
                                original,
                                value,
                                dtype,
                            )
                elif value is not None:
                    value = text_value(value)
            except (
                KeyError,
                TypeError,
                ValueError,
                ArithmeticError,
                pa.ArrowException,
                GDALException,
                GEOSException,
            ) as error:
                raise ExportError(
                    f"Cannot export {file.filename}: {column.name}. {error}"
                ) from error

            row.append(value)

        yield row


def files_for_export(generation):
    try:
        files = load_definition(generation.template.definition)
        sources = generation.template.definition["files"]
    except GenerationError as error:
        raise ExportError(str(error)) from error

    for file, source in zip(files, sources, strict=True):
        filename = file.filename
        if (
            "/" in filename
            or "\\" in filename
            or any(ord(char) < 32 or ord(char) == 127 for char in filename)
            or source.get("format") not in {"csv", "parquet"}
            or PurePosixPath(filename).suffix.lower() != f".{source['format']}"
        ):
            raise ExportError(f"Unsafe or unsupported filename: {filename}.")

    if (
        Entity.objects.filter(generation=generation)
        .exclude(file__in=[file.filename for file in files])
        .exists()
    ):
        raise ExportError("The generation contains files absent from its template.")

    return list(zip(files, sources, strict=True))


def build_generation_preview(generation):
    preview = []
    for file, source in files_for_export(generation):
        schema = (
            export_schema(file, source.get("source_schema"))
            if source["format"] == "parquet"
            else None
        )
        rows = [
            [
                None
                if value is None
                else "0x" + value.hex()
                if isinstance(value, bytes)
                else text_value(value)
                for value in row
            ]
            for row in rows_for_file(generation, file, schema, limit=5)
        ]
        preview.append(
            {
                "filename": file.filename,
                "columns": [
                    {"name": column.name, "value_type": column.value_type}
                    for column in file.columns
                ],
                "rows": rows,
            }
        )

    return {"files": preview}


def build_generation_archive(generation):
    files = files_for_export(generation)

    archive = TemporaryFile()
    try:
        with ZipFile(archive, "w", compression=ZIP_DEFLATED, allowZip64=True) as output:
            for file, source in files:
                schema = (
                    export_schema(file, source.get("source_schema"))
                    if source["format"] == "parquet"
                    else None
                )
                rows = rows_for_file(generation, file, schema)
                with output.open(file.filename, "w", force_zip64=True) as member:
                    if schema is None:
                        with io.TextIOWrapper(
                            member, encoding="utf-8", newline=""
                        ) as text:
                            writer = csv.writer(text, quoting=csv.QUOTE_NOTNULL)
                            writer.writerow([column.name for column in file.columns])
                            writer.writerows(rows)
                    else:
                        with pq.ParquetWriter(member, schema) as writer:
                            for batch in batched(rows, BATCH_SIZE):
                                table = pa.Table.from_arrays(
                                    [
                                        pa.array(values, type=field.type)
                                        for values, field in zip(
                                            zip(*batch, strict=True),
                                            schema,
                                            strict=True,
                                        )
                                    ],
                                    schema=schema,
                                )
                                writer.write_table(table)

        archive.seek(0)
        return archive
    except BaseException:
        archive.close()
        raise
