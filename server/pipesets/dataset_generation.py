import math
import random
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, localcontext
from itertools import pairwise
from uuid import uuid4
from zoneinfo import ZoneInfo

import duckdb
from django.contrib.gis.geos import GEOSGeometry, MultiLineString, Point, Polygon
from django.core.exceptions import ValidationError
from django.db import connection
from faker import Faker

from pipesets.district_catalog import get_district, get_prefecture
from pipesets.models import Entity
from pipesets.models.template_contract import Inference, validate_inference

BATCH_SIZE = 1000


class GenerationError(ValueError):
    pass


def load_definition(definition):
    try:
        files = definition["files"]
        inference = Inference.model_validate(
            {
                "files": [
                    {
                        **{
                            key: file[key]
                            for key in ("filename", "columns", "primary_key")
                        },
                        "metadata": file.get("metadata"),
                    }
                    for file in files
                ]
            }
        )
        if not files or len({file.filename for file in inference.files}) != len(files):
            raise ValueError("Filenames must be nonempty and unique.")

        samples = []
        for file in inference.files:
            names = [column.name for column in file.columns]
            if not names or not all(names) or len(set(names)) != len(names):
                raise ValueError("Column names must be nonempty and unique.")

            samples.append({"filename": file.filename, "column_names": names})

        validate_inference(inference, samples)
    except (
        ValueError,
        TypeError,
        KeyError,
        ArithmeticError,
    ) as error:
        raise GenerationError("The saved template definition is invalid.") from error

    return inference.files


def load_roads(generation):
    try:
        area = (
            get_district(generation.district_id)
            if generation.district_id
            else get_prefecture(generation.prefecture_id)
        )
    except (OSError, duckdb.Error) as error:
        raise GenerationError("Area boundary data is unavailable.") from error

    if area is None:
        raise GenerationError("The selected area boundary was not found.")

    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('osm.roads') IS NOT NULL")
        if not cursor.fetchone()[0]:
            raise GenerationError(
                "Road data is not installed. Activate road data first."
            )

        cursor.execute(
            """
            SELECT ST_AsBinary(geom)
            FROM osm.roads
            WHERE ST_CoveredBy(geom, ST_GeomFromWKB(%s, 4326))
            ORDER BY osm_id
            """,
            [bytes(area[1])],
        )
        roads = [
            GEOSGeometry(memoryview(row[0]), srid=4326) for row in cursor.fetchall()
        ]

    if not roads:
        raise GenerationError("No roads were found in the selected area.")

    if any(
        road.geom_type != "LineString"
        or road.empty
        or not road.valid
        or road.length == 0
        for road in roads
    ):
        raise GenerationError("The selected roads contain unusable geometry.")

    return roads


def road_geometry(road, geometry_type):
    if geometry_type == "LineString":
        return road

    if geometry_type == "MultiLineString":
        return MultiLineString(road, srid=road.srid)

    zone = min(60, max(1, math.floor((road.centroid.x + 180) / 6) + 1))
    metric = road.transform(32600 + zone, clone=True)
    distance = random.random() * metric.length
    for (start, end), (source_start, source_end) in zip(
        pairwise(metric.coords), pairwise(road.coords), strict=True
    ):
        length = math.hypot(end[0] - start[0], end[1] - start[1])
        if length > 0 and distance <= length:
            fraction = distance / length
            point = Point(
                source_start[0] + fraction * (source_end[0] - source_start[0]),
                source_start[1] + fraction * (source_end[1] - source_start[1]),
                srid=4326,
            )
            break

        distance -= length
    else:
        raise GenerationError("Cannot place geometry on the selected road.")

    if geometry_type == "Point":
        return point

    zone = min(60, max(1, math.floor((point.x + 180) / 6) + 1))
    point.transform(32600 + zone)
    square = Polygon.from_bbox((point.x - 5, point.y - 5, point.x + 5, point.y + 5))
    square.srid = point.srid
    return square.transform(4326, clone=True)


def choice_value(value, value_type):
    if value_type == "integer":
        number = Decimal(value)
        if not number.is_finite() or number != number.to_integral_value():
            raise ValueError("Choice must be an integer.")

        return int(number)

    if value_type == "decimal":
        if not Decimal(value).is_finite():
            raise ValueError("Choice must be a finite decimal.")

        return value

    if value_type == "boolean":
        if value.lower() not in {"true", "false", "1", "0"}:
            raise ValueError("Choice must be a boolean.")

        return value.lower() in {"true", "1"}

    if value_type == "date":
        return date.fromisoformat(value).isoformat()

    if value_type == "timestamp":
        return datetime.fromisoformat(value).isoformat()

    return value


def column_value(column, index, fake):
    if column.value_type == "null":
        return None

    if column.value_type == "empty":
        return ""

    rule = column.rule
    if rule.kind == "sequence":
        return index if column.value_type == "integer" else str(index)

    if rule.kind == "uuid":
        return str(uuid4())

    if rule.kind == "choices":
        return choice_value(random.choice(rule.values), column.value_type)

    if rule.kind == "integer_range":
        return random.randint(int(Decimal(rule.min)), int(Decimal(rule.max)))

    if rule.kind == "decimal_range":
        with localcontext() as context:
            context.prec = max(len(rule.min), len(rule.max)) + rule.scale + 2
            lower = int(Decimal(rule.min).scaleb(rule.scale))
            upper = int(Decimal(rule.max).scaleb(rule.scale))
            return format(
                Decimal(random.randint(lower, upper)).scaleb(-rule.scale), "f"
            )

    if rule.kind == "boolean":
        return bool(random.getrandbits(1))

    if rule.kind == "date_range":
        lower, upper = date.fromisoformat(rule.min), date.fromisoformat(rule.max)
        return (
            lower + timedelta(days=random.randint(0, (upper - lower).days))
        ).isoformat()

    if rule.kind == "timestamp_range":
        lower, upper = (
            datetime.fromisoformat(rule.min),
            datetime.fromisoformat(rule.max),
        )
        if rule.timezone is not None:
            lower, upper = lower.astimezone(UTC), upper.astimezone(UTC)

        lower = lower.replace(microsecond=0) + timedelta(
            seconds=bool(lower.microsecond)
        )
        upper = upper.replace(microsecond=0)
        if lower > upper:
            raise ValueError("No whole-second timestamp exists in the range.")

        value = lower + timedelta(
            seconds=random.randint(0, (upper - lower) // timedelta(seconds=1))
        )
        if rule.timezone is not None:
            zone = (
                datetime.fromisoformat(rule.min).tzinfo
                if rule.timezone.startswith(("+", "-"))
                else ZoneInfo(rule.timezone)
            )
            value = value.astimezone(zone)

        return value.isoformat()

    if rule.kind == "faker":
        provider = "phone_number" if rule.provider == "phone" else rule.provider
        return getattr(fake[rule.locale], provider)()

    raise ValueError("Unsupported generation rule.")


def generate_entities(generation):
    files = load_definition(generation.template.definition)
    roads = load_roads(generation)
    keys = {}
    locales = {
        column.rule.locale
        for file in files
        for column in file.columns
        if column.rule is not None and column.rule.kind == "faker"
    }
    fake = {locale: Faker(locale) for locale in locales}

    while files:
        for file in files:
            foreign_keys = [
                c
                for c in file.columns
                if c.rule is not None and c.rule.kind == "foreign_key"
            ]
            if all(c.rule.filename in keys for c in foreign_keys):
                break
        else:
            raise GenerationError("The saved template contains unresolved references.")

        for column in foreign_keys:
            target_keys = keys[column.rule.filename]
            if len(target_keys) != len(roads):
                raise GenerationError(
                    f"Reference target is empty or incomplete: {file.filename}."
                )

            if column.rule.row_offset >= len(target_keys):
                raise GenerationError(
                    f"Too many foreign key record groups for {file.filename}: "
                    f"{column.rule.filename}."
                )

        file_keys = []
        batch = []
        for index, road in enumerate(roads, start=1):
            attributes = {}
            geometry = None
            for column in file.columns:
                try:
                    if column.value_type == "geometry":
                        geometry = road_geometry(road, column.rule.type)
                        continue

                    if column.rule is not None and column.rule.kind == "foreign_key":
                        target_keys = keys[column.rule.filename]
                        value = target_keys[
                            (index - 1 + column.rule.row_offset) % len(target_keys)
                        ]
                    elif column.name == file.primary_key and column.rule.kind != "uuid":
                        value = index if column.value_type == "integer" else str(index)
                    else:
                        value = column_value(column, index, fake)
                except (ValueError, TypeError, ArithmeticError) as error:
                    raise GenerationError(
                        f"Cannot generate a value for {file.filename}: {column.name}."
                    ) from error

                attributes[column.name] = value

            entity = Entity(
                generation=generation,
                file=file.filename,
                attributes=attributes,
                geometry=geometry,
            )
            try:
                entity.full_clean(exclude=["generation"])
            except ValidationError as error:
                raise GenerationError(
                    f"Generated entity is invalid: {file.filename}."
                ) from error

            batch.append(entity)
            if file.primary_key is not None:
                file_keys.append(attributes[file.primary_key])

            if len(batch) == BATCH_SIZE:
                Entity.objects.bulk_create(batch, batch_size=BATCH_SIZE)
                batch = []

        Entity.objects.bulk_create(batch, batch_size=BATCH_SIZE)
        keys[file.filename] = file_keys
        files.remove(file)
