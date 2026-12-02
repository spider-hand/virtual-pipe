from unittest.mock import patch
from uuid import UUID, uuid4

import duckdb
import pytest
from django.contrib.gis.geos import GEOSGeometry, Polygon
from django.db import connection

from pipesets import dataset_generation as generator
from pipesets.models import Entity, Generation, Template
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
                    "LINESTRING(139.705 35.605, 139.715 35.615)",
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
    "area",
    [
        pytest.param({"district_id": "13101"}, id="district-boundary-selects-roads"),
        pytest.param(
            {"prefecture_id": "13", "district_id": ""},
            id="prefecture-boundary-selects-roads",
        ),
    ],
)
@pytest.mark.parametrize(
    "key_type",
    [
        pytest.param("integer", id="integer-keys-remain-numeric"),
        pytest.param("string", id="string-keys-remain-text"),
    ],
)
def test_generation_uses_only_whole_roads_covered_by_the_area_and_reports_success(
    generation, roads, client, area, key_type
):
    # Select the generation area and key type, and observe state when roads are loaded.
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
        # Run the dataset generation job.
        generate_dataset.run(str(generation.id))

    entities = list(Entity.objects.filter(generation=generation).order_by("id"))

    # Verify: Only roads covered by the area are saved with typed keys and whole geometries.
    assert [entity.attributes for entity in entities] == [
        {"id": index if key_type == "integer" else str(index)} for index in [1, 2]
    ]
    for entity, expected in zip(
        entities,
        [
            "SRID=4326;LINESTRING(139.71 35.605,139.71 35.615)",
            "SRID=4326;LINESTRING(139.705 35.605,139.715 35.615)",
        ],
        strict=True,
    ):
        assert entity.geometry.equals_exact(GEOSGeometry(expected), 1e-12)
    district, prefecture = roads
    (district if area.get("district_id") else prefecture).assert_called_once()

    # Fetch the current generation status.
    response = client.get(f"/api/generations/{generation.id}/")

    assert response.json() == {
        "id": str(generation.id),
        "status": "succeeded",
    }


@pytest.mark.parametrize(
    "geometry_type",
    [
        pytest.param("LineString", id="line"),
        pytest.param("MultiLineString", id="multiline"),
        pytest.param("Point", id="point"),
        pytest.param("Polygon", id="polygon"),
    ],
)
@pytest.mark.parametrize(
    "road_wkt",
    [
        pytest.param(
            "LINESTRING(139.70 35.61,139.71 35.61)",
            id="endpoint-touches-boundary",
        ),
        pytest.param(
            "LINESTRING(139.70 35.605,139.70 35.615)",
            id="road-lies-on-boundary",
        ),
    ],
)
def test_roads_touching_the_boundary_generate_entities(
    generation, roads, geometry_type, road_wkt
):
    # Keep one road touching the boundary and select the generated geometry type.
    generation.template.definition = {
        "files": [spatial_file("shapes.csv", geometry_type)]
    }
    generation.template.save()
    with connection.cursor() as cursor:
        cursor.execute("DELETE FROM osm.roads WHERE osm_id != 1")
        cursor.execute(
            "UPDATE osm.roads SET geom = ST_GeomFromText(%s, 4326) WHERE osm_id = 1",
            [road_wkt],
        )

    # Run the dataset generation job.
    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    # Verify: Boundary contact allows an entity of the requested type to be generated.
    assert generation.status == "succeeded", generation.failure_reason
    entity = Entity.objects.get(generation=generation)
    assert entity.attributes == {"id": 1}
    assert entity.geometry.geom_type == geometry_type
    road = GEOSGeometry(road_wkt, srid=4326)
    if geometry_type == "LineString":
        assert entity.geometry.equals_exact(road, 1e-12)
    elif geometry_type == "MultiLineString":
        assert entity.geometry.srid == 4326
        assert len(entity.geometry) == 1
        assert entity.geometry[0].equals_exact(road, 1e-12)
    elif geometry_type == "Point":
        assert road.distance(entity.geometry) < 1e-12
    else:
        assert entity.geometry.intersects(road)

        # Verify: A polygon placed along the boundary may extend outside the area.
        boundary = GEOSGeometry(memoryview(roads[0].return_value[1]), srid=4326)
        if boundary.boundary.covers(road):
            assert not boundary.covers(entity.geometry)


@pytest.mark.parametrize(
    "geometry_type",
    [
        pytest.param("LineString", id="line"),
        pytest.param("MultiLineString", id="multiline"),
        pytest.param("Point", id="point"),
        pytest.param("Polygon", id="polygon"),
    ],
)
@pytest.mark.parametrize(
    "road_wkt",
    [
        pytest.param(
            "LINESTRING(139.69 35.61,139.71 35.61)",
            id="road-crosses-boundary",
        ),
        pytest.param(
            "LINESTRING(139.705 35.61,139.69 35.61,139.715 35.615)",
            id="interior-endpoints-with-exterior-segment",
        ),
    ],
)
def test_only_roads_extending_outside_the_area_fail_generation_without_entities(
    generation, roads, geometry_type, road_wkt
):
    # Keep only a road extending outside the area and select the geometry type.
    generation.template.definition = {
        "files": [spatial_file("shapes.csv", geometry_type)]
    }
    generation.template.save()
    with connection.cursor() as cursor:
        cursor.execute("DELETE FROM osm.roads WHERE osm_id != 1")
        cursor.execute(
            "UPDATE osm.roads SET geom = ST_GeomFromText(%s, 4326) WHERE osm_id = 1",
            [road_wkt],
        )

    # Run the dataset generation job.
    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    # Verify: Without a wholly covered road, generation fails and saves no entities.
    assert generation.status == "failed"
    assert generation.failure_reason == "No roads were found in the selected area."
    assert not Entity.objects.filter(generation=generation).exists()


def test_related_files_generate_one_row_per_road_with_valid_keys_and_geometries(
    generation, roads, monkeypatch
):
    # Define spatial files and chained foreign keys in reverse dependency order with single-row batches.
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

    # Run the dataset generation job.
    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    # Verify: Each file has one row per road, consistent foreign keys, and the requested spatial geometry.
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
        for road_id, entity in zip([2, 4], grouped["points.csv"], strict=True):
            cursor.execute(
                "SELECT ST_DWithin(geom, ST_GeomFromWKB(%s, 4326), 1e-12) FROM osm.roads WHERE osm_id = %s",
                [bytes(entity.geometry.wkb), road_id],
            )
            assert cursor.fetchone()[0]

    for entity in grouped["squares.csv"]:
        assert entity.geometry.geom_type == "Polygon"
        assert entity.geometry.srid == 4326
        assert entity.geometry.valid
        metric = entity.geometry.transform(32654, clone=True)
        assert metric.area == pytest.approx(100, abs=0.001)
        assert metric.length == pytest.approx(40, abs=0.001)


def test_multiple_foreign_keys_preserve_record_groups_and_wrap_each_target_independently(
    generation, roads, monkeypatch
):
    # Define references before both targets, with matching keys, shifted keys, and single-row batches.
    monkeypatch.setattr(generator, "BATCH_SIZE", 1)
    first = spatial_file("nodes.csv", "Point", "string")
    first["columns"][0]["rule"] = {"kind": "uuid"}
    second = spatial_file("areas.csv", "Polygon")
    references = {
        "filename": "links.csv",
        "primary_key": None,
        "columns": [
            column(
                name,
                value_type,
                {
                    "kind": "foreign_key",
                    "filename": filename,
                    "column": "id",
                    "row_offset": offset,
                },
            )
            for name, value_type, filename, offset in [
                ("start_id", "string", "nodes.csv", 0),
                ("inspection_id", "string", "nodes.csv", 0),
                ("end_id", "string", "nodes.csv", 1),
                ("area_id", "integer", "areas.csv", 0),
                ("other_area_id", "integer", "areas.csv", 1),
            ]
        ],
    }
    generation.template.definition = {"files": [references, second, first]}
    generation.template.save()

    # Run the dataset generation job.
    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    # Verify: Every reference uses its own target, matching groups stay equal, and shifted groups wrap.
    assert generation.status == "succeeded", generation.failure_reason
    node_ids = list(
        Entity.objects.filter(generation=generation, file="nodes.csv")
        .order_by("id")
        .values_list("attributes__id", flat=True)
    )
    link_attributes = list(
        Entity.objects.filter(generation=generation, file="links.csv")
        .order_by("id")
        .values_list("attributes", flat=True)
    )
    assert link_attributes == [
        {
            "start_id": node_ids[index],
            "inspection_id": node_ids[index],
            "end_id": node_ids[(index + 1) % 2],
            "area_id": index + 1,
            "other_area_id": (index + 1) % 2 + 1,
        }
        for index in range(2)
    ]


@pytest.mark.parametrize(
    "road_count",
    [
        pytest.param(1, id="one-record-cannot-fill-two-groups"),
        pytest.param(2, id="two-records-cannot-fill-three-groups"),
    ],
)
def test_excess_foreign_key_record_groups_fail_without_saving_entities(
    generation, roads, monkeypatch, road_count
):
    # Provide one more reference group than target rows, with earlier target batches already saved.
    monkeypatch.setattr(generator, "BATCH_SIZE", 1)
    if road_count == 1:
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM osm.roads WHERE osm_id = 4")

    generation.template.definition["files"].append(
        {
            "filename": "links.csv",
            "primary_key": None,
            "columns": [
                column(
                    f"road_id_{offset}",
                    "integer",
                    {
                        "kind": "foreign_key",
                        "filename": "roads.csv",
                        "column": "id",
                        "row_offset": offset,
                    },
                )
                for offset in range(road_count + 1)
            ],
        }
    )
    generation.template.save()

    # Run the dataset generation job.
    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    # Verify: The error identifies both files and all generated entities are rolled back.
    assert generation.status == "failed"
    assert generation.failure_reason == (
        "Too many foreign key record groups for links.csv: roads.csv."
    )
    assert not Entity.objects.filter(generation=generation).exists()


def test_generated_attributes_are_saved_without_nulls_or_geometry_columns(
    generation, roads
):
    # Define nullable text, a precise decimal, a date, and generated Japanese text.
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

    # Run the dataset generation job.
    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    # Verify: Saved attributes preserve generated scalar values and omit geometry columns.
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


@pytest.mark.parametrize(
    "status",
    [
        pytest.param("generating", id="running-job-is-not-restarted"),
        pytest.param("succeeded", id="successful-job-is-not-restarted"),
        pytest.param("failed", id="failed-job-is-not-restarted"),
    ],
)
def test_duplicate_jobs_do_not_generate_entities(generation, status):
    # Move the generation out of its queued state and watch for road loading.
    generation.status = status
    generation.save()
    with patch.object(generator, "load_roads") as load:
        # Run the dataset generation job.
        generate_dataset.run(str(generation.id))
    load.assert_not_called()

    # Verify: The duplicate job loads no roads and creates no entities.
    assert not Entity.objects.exists()


def test_completed_generation_is_not_regenerated(generation, roads):
    # Generate the prepared roads and capture the saved entities.
    generate_dataset.run(str(generation.id))
    before = list(Entity.objects.values_list("id", "attributes"))

    # Deliver the same generation job again.
    generate_dataset.run(str(generation.id))

    # Verify: A repeated job leaves the existing entity IDs and attributes unchanged.
    assert list(Entity.objects.values_list("id", "attributes")) == before


def test_deleted_generation_job_is_ignored():
    # Run a job for a generation ID that does not exist.
    generate_dataset.run(str(uuid4()))

    # Verify: A job for a missing generation creates no entities.
    assert not Entity.objects.exists()


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param("missing_boundary", id="missing-boundary-fails"),
        pytest.param("unavailable_boundary", id="unavailable-catalog-fails"),
        pytest.param("missing_roads", id="missing-road-table-fails"),
        pytest.param("no_matching_roads", id="roads-outside-area-fail"),
    ],
)
def test_missing_geographic_data_fails_without_entities(
    generation, roads, failure, client
):
    # Make the selected boundary or road data unavailable for generation.
    if failure == "missing_boundary":
        roads[0].return_value = None
    elif failure == "unavailable_boundary":
        roads[0].side_effect = duckdb.IOException("Unavailable")
    else:
        with connection.cursor() as cursor:
            cursor.execute(
                "DROP TABLE osm.roads"
                if failure == "missing_roads"
                else "DELETE FROM osm.roads WHERE osm_id != 3"
            )

    # Run the dataset generation job.
    generate_dataset.run(str(generation.id))

    # Fetch the current generation status.
    status = client.get(f"/api/generations/{generation.id}/").json()

    # Verify: The API reports failure with a reason and no entities are saved.
    assert status["status"] == "failed"
    assert status["failure_reason"]
    assert not Entity.objects.exists()


def test_later_file_failure_rolls_back_already_saved_entities(generation, roads):
    # Append a file with an integer choice that cannot be converted.
    invalid = spatial_file("invalid.csv", "Point")
    invalid["columns"].append(
        column("bad", "integer", {"kind": "choices", "values": ["invalid"]})
    )
    generation.template.definition["files"].append(invalid)
    generation.template.save()

    # Run the dataset generation job.
    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    # Verify: The failing column is identified and all earlier entity writes are rolled back.
    assert generation.status == "failed"
    assert generation.failure_reason == "Cannot generate a value for invalid.csv: bad."
    assert not Entity.objects.exists()


def test_unusable_road_geometry_fails_without_entities(generation, roads):
    # Replace an intersecting road with a zero-length line.
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE osm.roads SET geom = ST_GeomFromText('LINESTRING(139.71 35.61,139.71 35.61)', 4326) WHERE osm_id = 1"
        )

    # Run the dataset generation job.
    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    # Verify: Generation fails with a geometry error and saves no entities.
    assert generation.status == "failed"
    assert generation.failure_reason == "The selected roads contain unusable geometry."
    assert not Entity.objects.exists()


def test_unexpected_failure_rolls_back_entities_and_returns_safe_reason(
    generation, roads
):
    # Make entity persistence raise an error containing private details.
    with patch.object(
        Entity.objects, "bulk_create", side_effect=RuntimeError("private detail")
    ):
        # Run the dataset generation job.
        generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    # Verify: Generation rolls back entities and reports a safe reason without private error details.
    assert generation.status == "failed"
    assert "worker logs" in generation.failure_reason
    assert "private detail" not in generation.failure_reason
    assert not Entity.objects.exists()


@pytest.mark.parametrize(
    "definition",
    [
        pytest.param(None, id="null-definition-is-rejected"),
        pytest.param({}, id="missing-files-is-rejected"),
        pytest.param({"files": []}, id="empty-files-are-rejected"),
        pytest.param(
            {"files": [{"filename": "mains.csv"}]}, id="incomplete-file-is-rejected"
        ),
        pytest.param(
            {"files": [spatial_file("x.csv", "Point"), spatial_file("x.csv", "Point")]},
            id="duplicate-filenames-are-rejected",
        ),
    ],
)
def test_invalid_definitions_are_rejected_before_generation(generation, definition):
    # Save the selected invalid template definition.
    generation.template.definition = definition
    generation.template.save()

    # Run the dataset generation job.
    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    # Verify: Generation fails with an invalid-definition reason before saving any entities.
    assert generation.status == "failed"
    assert generation.failure_reason == "The saved template definition is invalid."
    assert not Entity.objects.exists()


def test_null_attributes_are_saved_alongside_empty_strings(generation, roads):
    # Define a null column and a nullable empty-string choice column.
    generation.template.definition["files"][0]["columns"].extend(
        [
            column("missing", "null", None, True),
            column("empty", "string", {"kind": "choices", "values": [""]}, True),
        ]
    )
    generation.template.save()

    # Generate the dataset from the prepared roads.
    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    # Verify that every generated record stores null and empty text distinctly.
    assert generation.status == "succeeded", generation.failure_reason
    entities = Entity.objects.filter(generation=generation)
    assert entities.exists()
    for entity in entities:
        assert entity.attributes["missing"] is None
        assert entity.attributes["empty"] == ""
