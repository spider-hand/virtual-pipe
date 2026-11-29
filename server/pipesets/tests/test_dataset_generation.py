from unittest.mock import patch
from uuid import UUID, uuid4

import duckdb
import pytest
from django.contrib.gis.geos import GEOSGeometry, Polygon
from django.db import connection
from faker import Faker

from pipesets import dataset_generation as generator
from pipesets.models import Entity, Generation, Template
from pipesets.models.template_contract import Column
from pipesets.tasks.generation import generate_dataset

pytestmark = pytest.mark.django_db(transaction=True)


def column(name, value_type, rule, nullable=False):
    return {"name": name, "value_type": value_type, "nullable": nullable, "rule": rule}


def spatial_file(filename, geometry_type, key_type="integer"):
    return {
        "filename": filename,
        "primary_key": "id",
        "columns": [
            column("id", key_type, {"kind": "choices", "values": ["99"]}),
            column(
                "shape",
                "geometry",
                {
                    "kind": "geometry",
                    "type": geometry_type,
                    "encoding": "wkt",
                    "crs": "EPSG:6677",
                },
            ),
        ],
        "format": "csv",
        "source_row_count": 999,
        "source_schema": None,
    }


@pytest.fixture
def generation():
    template = Template.objects.create(
        name="Road dataset",
        file_count=1,
        status="succeeded",
        definition={"files": [spatial_file("roads.csv", "LineString")]},
    )
    return Generation.objects.create(
        name="生成データ", template=template, district_id="13101"
    )


@pytest.fixture
def roads(monkeypatch):
    boundary = Polygon.from_bbox((139.70, 35.60, 139.72, 35.62))
    boundary.srid = 4326
    get_district = patch.object(
        generator, "get_district", return_value=("Test area", boundary.wkb)
    )
    get_prefecture = patch.object(
        generator, "get_prefecture", return_value=("Test prefecture", boundary.wkb)
    )
    with get_district as district, get_prefecture as prefecture:
        with connection.cursor() as cursor:
            cursor.execute("CREATE SCHEMA IF NOT EXISTS osm")
            cursor.execute(
                "CREATE TABLE osm.roads (osm_id bigint PRIMARY KEY, geom geometry(LineString, 4326))"
            )
            for identifier, geometry in enumerate(
                [
                    "LINESTRING(139.69 35.61, 139.71 35.61)",
                    "LINESTRING(139.71 35.605, 139.71 35.615)",
                    "LINESTRING(140 36, 140.01 36.01)",
                ],
                start=1,
            ):
                cursor.execute(
                    "INSERT INTO osm.roads VALUES (%s, ST_GeomFromText(%s, 4326))",
                    [identifier, geometry],
                )

        monkeypatch.setattr(generator.random, "random", lambda: 0.5)
        yield district, prefecture

        with connection.cursor() as cursor:
            cursor.execute("DROP TABLE IF EXISTS osm.roads")


@pytest.mark.parametrize(
    "area", [{"district_id": "13101"}, {"prefecture_id": "13", "district_id": ""}]
)
@pytest.mark.parametrize("key_type", ["integer", "string"])
def test_generation_uses_whole_intersecting_roads_and_reports_success(
    generation, roads, client, area, key_type
):
    generation.template.definition["files"][0]["columns"][0]["value_type"] = key_type
    generation.template.save()
    for field, value in area.items():
        setattr(generation, field, value)
    generation.save()

    load_roads = generator.load_roads

    def verify_generating(current):
        assert Generation.objects.get(pk=current.id).status == "generating"
        assert not Entity.objects.filter(generation=current).exists()
        return load_roads(current)

    with patch.object(generator, "load_roads", side_effect=verify_generating):
        generate_dataset.run(str(generation.id))

    entities = list(Entity.objects.filter(generation=generation).order_by("id"))
    assert [entity.attributes for entity in entities] == [
        {"id": index if key_type == "integer" else str(index)} for index in [1, 2]
    ]
    assert entities[0].geometry.equals_exact(
        GEOSGeometry("SRID=4326;LINESTRING(139.69 35.61,139.71 35.61)"), 1e-12
    )
    assert entities[0].geometry.extent[0] < 139.70
    district, prefecture = roads
    (district if area.get("district_id") else prefecture).assert_called_once()
    assert client.get(f"/api/generations/{generation.id}/").json() == {
        "id": str(generation.id),
        "status": "succeeded",
    }


def test_related_files_generate_one_row_per_road_with_valid_keys_and_geometries(
    generation, roads, monkeypatch
):
    monkeypatch.setattr(generator, "BATCH_SIZE", 1)
    files = [
        spatial_file("lines.csv", "LineString", "string"),
        spatial_file("points.csv", "Point"),
        spatial_file("squares.csv", "Polygon"),
    ]
    files[0]["columns"][0]["rule"] = {"kind": "uuid"}
    files[1]["columns"].append(
        column(
            "line_id",
            "string",
            {"kind": "foreign_key", "filename": "lines.csv", "column": "id"},
        )
    )
    files.extend(
        [
            {
                "filename": "details.csv",
                "primary_key": "id",
                "columns": [
                    column(
                        "id",
                        "string",
                        {
                            "kind": "foreign_key",
                            "filename": "lines.csv",
                            "column": "id",
                        },
                    ),
                ],
            },
            {
                "filename": "history.parquet",
                "primary_key": None,
                "columns": [
                    column(
                        "detail_id",
                        "string",
                        {
                            "kind": "foreign_key",
                            "filename": "details.csv",
                            "column": "id",
                        },
                    ),
                ],
            },
        ]
    )
    generation.template.definition = {"files": list(reversed(files))}
    generation.template.save()

    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    assert generation.status == "succeeded", generation.failure_reason
    grouped = {
        file["filename"]: list(
            Entity.objects.filter(
                generation=generation, file=file["filename"]
            ).order_by("id")
        )
        for file in files
    }
    assert all(len(rows) == 2 for rows in grouped.values())
    line_ids = [row.attributes["id"] for row in grouped["lines.csv"]]
    assert len(set(line_ids)) == 2
    assert all(UUID(value).version == 4 for value in line_ids)
    assert [row.attributes["line_id"] for row in grouped["points.csv"]] == line_ids
    assert [row.attributes["id"] for row in grouped["details.csv"]] == line_ids
    assert [
        row.attributes["detail_id"] for row in grouped["history.parquet"]
    ] == line_ids
    assert all(
        row.geometry is None
        for name in ["details.csv", "history.parquet"]
        for row in grouped[name]
    )
    assert [row.attributes["id"] for row in grouped["points.csv"]] == [1, 2]

    with connection.cursor() as cursor:
        for index, entity in enumerate(grouped["points.csv"], start=1):
            cursor.execute(
                "SELECT ST_DWithin(geom, ST_GeomFromWKB(%s, 4326), 1e-12) FROM osm.roads WHERE osm_id = %s",
                [bytes(entity.geometry.wkb), index],
            )
            assert cursor.fetchone()[0]

    for entity in grouped["squares.csv"]:
        assert entity.geometry.geom_type == "Polygon"
        assert entity.geometry.srid == 4326
        assert entity.geometry.valid
        metric = entity.geometry.transform(32654, clone=True)
        assert metric.area == pytest.approx(100, abs=0.001)
        assert metric.length == pytest.approx(40, abs=0.001)


def test_generated_attributes_are_saved_without_nulls_or_geometry_columns(
    generation, roads
):
    generation.template.definition["files"][0]["columns"].extend(
        [
            column("label", "string", {"kind": "choices", "values": ["0001"]}, True),
            column(
                "amount",
                "decimal",
                {"kind": "decimal_range", "min": "1.20", "max": "1.20", "scale": 2},
            ),
            column(
                "date",
                "date",
                {"kind": "date_range", "min": "2026-01-01", "max": "2026-01-01"},
            ),
            column(
                "note",
                "string",
                {"kind": "faker", "provider": "text", "locale": "ja_JP"},
            ),
        ]
    )
    generation.template.save()

    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    assert generation.status == "succeeded", generation.failure_reason
    for entity in Entity.objects.filter(generation=generation):
        assert entity.attributes == {
            "id": entity.attributes["id"],
            "label": "0001",
            "amount": "1.20",
            "date": "2026-01-01",
            "note": entity.attributes["note"],
        }
        assert entity.attributes["note"]


@pytest.mark.parametrize("status", ["generating", "succeeded", "failed"])
def test_duplicate_jobs_do_not_generate_entities(generation, status):
    generation.status = status
    generation.save()
    with patch.object(generator, "load_roads") as load:
        generate_dataset.run(str(generation.id))
    load.assert_not_called()
    assert not Entity.objects.exists()


def test_completed_generation_is_not_regenerated(generation, roads):
    generate_dataset.run(str(generation.id))
    before = list(Entity.objects.values_list("id", "attributes"))
    generate_dataset.run(str(generation.id))
    assert list(Entity.objects.values_list("id", "attributes")) == before


def test_deleted_generation_job_is_ignored():
    generate_dataset.run(str(uuid4()))
    assert not Entity.objects.exists()


@pytest.mark.parametrize(
    "failure",
    ["missing_boundary", "unavailable_boundary", "missing_roads", "no_matching_roads"],
)
def test_missing_geographic_data_fails_without_entities(
    generation, roads, failure, client
):
    if failure == "missing_boundary":
        roads[0].return_value = None
    elif failure == "unavailable_boundary":
        roads[0].side_effect = duckdb.IOException("Unavailable")
    else:
        with connection.cursor() as cursor:
            cursor.execute(
                "DROP TABLE osm.roads"
                if failure == "missing_roads"
                else "DELETE FROM osm.roads WHERE osm_id < 3"
            )

    generate_dataset.run(str(generation.id))
    status = client.get(f"/api/generations/{generation.id}/").json()
    assert status["status"] == "failed"
    assert status["failure_reason"]
    assert not Entity.objects.exists()


def test_later_file_failure_rolls_back_already_saved_entities(generation, roads):
    invalid = spatial_file("invalid.csv", "Point")
    invalid["columns"].append(
        column("bad", "integer", {"kind": "choices", "values": ["invalid"]})
    )
    generation.template.definition["files"].append(invalid)
    generation.template.save()

    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    assert generation.status == "failed"
    assert generation.failure_reason == "Cannot generate a value for invalid.csv: bad."
    assert not Entity.objects.exists()


def test_unusable_road_geometry_fails_without_entities(generation, roads):
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE osm.roads SET geom = ST_GeomFromText('LINESTRING(139.71 35.61,139.71 35.61)', 4326) WHERE osm_id = 1"
        )

    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    assert generation.status == "failed"
    assert generation.failure_reason == "The selected roads contain unusable geometry."
    assert not Entity.objects.exists()


def test_unexpected_failure_rolls_back_entities_and_returns_safe_reason(
    generation, roads
):
    with patch.object(
        Entity.objects, "bulk_create", side_effect=RuntimeError("private detail")
    ):
        generate_dataset.run(str(generation.id))
    generation.refresh_from_db()
    assert generation.status == "failed"
    assert "worker logs" in generation.failure_reason
    assert "private detail" not in generation.failure_reason
    assert not Entity.objects.exists()


@pytest.mark.parametrize(
    "definition",
    [
        None,
        {},
        {"files": []},
        {"files": [spatial_file("x.csv", "Point"), spatial_file("x.csv", "Point")]},
    ],
)
def test_invalid_definitions_are_rejected_before_generation(generation, definition):
    generation.template.definition = definition
    generation.template.save()
    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()
    assert generation.status == "failed"
    assert generation.failure_reason == "The saved template definition is invalid."
    assert not Entity.objects.exists()


@pytest.mark.parametrize(
    "value_type,rule,expected",
    [
        ("string", {"kind": "choices", "values": ["0001"]}, "0001"),
        ("integer", {"kind": "choices", "values": ["12"]}, 12),
        (
            "decimal",
            {"kind": "choices", "values": ["12345678901234567890.123"]},
            "12345678901234567890.123",
        ),
        ("boolean", {"kind": "choices", "values": ["false"]}, False),
        ("date", {"kind": "choices", "values": ["2026-01-01"]}, "2026-01-01"),
        (
            "timestamp",
            {"kind": "choices", "values": ["2026-01-01T12:00:00+09:00"]},
            "2026-01-01T12:00:00+09:00",
        ),
        ("integer", {"kind": "sequence"}, 3),
        ("string", {"kind": "sequence"}, "3"),
    ],
)
def test_values_preserve_the_declared_scalar_type(value_type, rule, expected):
    result = generator.column_value(
        Column.model_validate(column("value", value_type, rule, True)), 3, {}
    )
    assert result == expected
    assert type(result) is type(expected)


@pytest.mark.parametrize("upper", [False, True])
@pytest.mark.parametrize(
    "value_type,rule,bounds",
    [
        ("integer", {"kind": "integer_range", "min": "-2", "max": "5"}, (-2, 5)),
        (
            "decimal",
            {
                "kind": "decimal_range",
                "min": "12345678901234567890.12",
                "max": "12345678901234567890.14",
                "scale": 2,
            },
            ("12345678901234567890.12", "12345678901234567890.14"),
        ),
        (
            "date",
            {"kind": "date_range", "min": "2026-01-01", "max": "2026-01-03"},
            ("2026-01-01", "2026-01-03"),
        ),
        (
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "2026-01-01T00:00:00.1+09:00",
                "max": "2026-01-01T00:00:02.9+09:00",
                "timezone": "Asia/Tokyo",
            },
            ("2026-01-01T00:00:01+09:00", "2026-01-01T00:00:02+09:00"),
        ),
        (
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "2026-01-01T00:00:00",
                "max": "2026-01-01T00:00:02",
                "timezone": None,
            },
            ("2026-01-01T00:00:00", "2026-01-01T00:00:02"),
        ),
    ],
)
def test_ranges_include_both_representable_bounds(
    monkeypatch, upper, value_type, rule, bounds
):
    monkeypatch.setattr(
        generator.random, "randint", lambda lower, higher: higher if upper else lower
    )
    assert (
        generator.column_value(
            Column.model_validate(column("value", value_type, rule)), 1, {}
        )
        == bounds[int(upper)]
    )


@pytest.mark.parametrize("bit", [0, 1])
def test_boolean_values_use_both_random_outcomes(monkeypatch, bit):
    monkeypatch.setattr(generator.random, "getrandbits", lambda _: bit)
    assert generator.column_value(
        Column.model_validate(column("value", "boolean", {"kind": "boolean"})), 1, {}
    ) is bool(bit)


@pytest.mark.parametrize("locale", ["ja_JP", "en_US"])
@pytest.mark.parametrize(
    "provider", ["text", "name", "address", "company", "email", "phone"]
)
def test_faker_values_are_generated_for_each_supported_provider_and_locale(
    provider, locale
):
    value = generator.column_value(
        Column.model_validate(
            column(
                "value",
                "string",
                {"kind": "faker", "provider": provider, "locale": locale},
            )
        ),
        1,
        {locale: Faker(locale)},
    )
    assert isinstance(value, str) and value


@pytest.mark.parametrize(
    "value_type,value",
    [
        ("integer", "1.2"),
        ("decimal", "NaN"),
        ("boolean", "unknown"),
        ("date", "invalid"),
        ("timestamp", "invalid"),
    ],
)
def test_unusable_choices_are_rejected(value_type, value):
    with pytest.raises(ValueError):
        generator.column_value(
            Column.model_validate(
                column("value", value_type, {"kind": "choices", "values": [value]})
            ),
            1,
            {},
        )


def test_timestamp_range_without_a_whole_second_is_rejected():
    definition = column(
        "value",
        "timestamp",
        {
            "kind": "timestamp_range",
            "min": "2026-01-01T00:00:00.1",
            "max": "2026-01-01T00:00:00.9",
            "timezone": None,
        },
    )

    with pytest.raises(ValueError, match="No whole-second timestamp"):
        generator.column_value(Column.model_validate(definition), 1, {})


@pytest.mark.parametrize("fraction", [0, 0.25, 0.75, 0.999999])
def test_points_follow_the_road_across_segments(monkeypatch, fraction):
    road = GEOSGeometry(
        "SRID=4326;LINESTRING(139.7 35.6,139.7 35.6,139.7 35.61,139.72 35.61)"
    )
    monkeypatch.setattr(generator.random, "random", lambda: fraction)

    point = generator.road_geometry(road, "Point")

    assert point.srid == 4326
    assert road.distance(point) < 1e-12
    if fraction == 0:
        assert point.coords == road.coords[0]
