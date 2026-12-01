import base64
import csv
import io
from uuid import uuid4
from zipfile import ZipFile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from django.contrib.gis.geos import GEOSGeometry

from pipesets.models import Entity, Generation, Template

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def generation():
    # Define ordered output columns, including nullable text and transformed geometry.
    template = Template.objects.create(
        name="Preview",
        file_count=1,
        status="succeeded",
        definition={
            "files": [
                {
                    "filename": "pipes.csv",
                    "format": "csv",
                    "primary_key": "id",
                    "columns": [
                        {
                            "name": "id",
                            "value_type": "string",
                            "nullable": False,
                            "rule": {"kind": "sequence"},
                        },
                        {
                            "name": "note",
                            "value_type": "string",
                            "nullable": True,
                            "rule": {"kind": "choices", "values": ["text"]},
                        },
                        {
                            "name": "shape",
                            "value_type": "geometry",
                            "nullable": False,
                            "rule": {
                                "kind": "geometry",
                                "type": "LineString",
                                "encoding": "wkt",
                                "crs": "EPSG:6677",
                            },
                        },
                    ],
                }
            ]
        },
    )

    return Generation.objects.create(
        name="Preview", template=template, district_id="13101", status="succeeded"
    )


def test_preview_matches_export_values_and_limits_each_file_to_five_rows(
    client, generation
):
    # Save more than five rows and an attribute-only related file in template order.
    files = generation.template.definition["files"]
    files.append(
        {
            "filename": "details.csv",
            "format": "csv",
            "primary_key": "id",
            "columns": [
                {
                    "name": "id",
                    "value_type": "string",
                    "nullable": False,
                    "rule": {"kind": "sequence"},
                },
                {
                    "name": "pipe_id",
                    "value_type": "string",
                    "nullable": False,
                    "rule": {
                        "kind": "foreign_key",
                        "filename": "pipes.csv",
                        "column": "id",
                    },
                },
            ],
        }
    )
    generation.template.save()
    for index in range(7):
        Entity.objects.create(
            generation=generation,
            file="pipes.csv",
            attributes={
                "id": str(index),
                "note": None if index == 0 else "" if index == 1 else "text",
            },
            geometry=GEOSGeometry("SRID=4326;LINESTRING(139.70 35.60,139.71 35.61)"),
        )
        Entity.objects.create(
            generation=generation,
            file="details.csv",
            attributes={"id": str(index), "pipe_id": str(index)},
        )

    # Retrieve the sample and the actual archive.
    response = client.get(f"/api/generations/{generation.id}/preview/")
    exported = client.get(f"/api/generations/{generation.id}/export/")

    # Verify that every file and sampled value matches the export, including null and empty text.
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    preview = response.json()["files"]
    assert [file["filename"] for file in preview] == ["pipes.csv", "details.csv"]
    try:
        with ZipFile(io.BytesIO(b"".join(exported.streaming_content))) as archive:
            for file in preview:
                rows = list(
                    csv.reader(
                        io.StringIO(archive.read(file["filename"]).decode()),
                        quoting=csv.QUOTE_NOTNULL,
                    )
                )
                assert [column["name"] for column in file["columns"]] == rows[0]
                assert file["rows"] == rows[1:6]
                assert len(file["rows"]) == 5
    finally:
        exported.close()
    assert preview[0]["rows"][0][1] is None
    assert preview[0]["rows"][1][1] == ""
    assert "139.7" not in preview[0]["rows"][0][2]


@pytest.mark.parametrize(
    "count",
    [
        pytest.param(0, id="empty-file-retains-columns"),
        pytest.param(3, id="short-file-keeps-all-rows"),
    ],
)
def test_preview_keeps_columns_and_available_rows(client, generation, count):
    # Save zero or fewer than five records.
    for index in range(count):
        Entity.objects.create(
            generation=generation,
            file="pipes.csv",
            attributes={"id": str(index), "note": "text"},
            geometry=GEOSGeometry("SRID=4326;LINESTRING(139.70 35.60,139.71 35.61)"),
        )

    # Fetch the sample for the generated file.
    response = client.get(f"/api/generations/{generation.id}/preview/")

    # Verify that the schema is present independently of row count.
    assert response.status_code == 200
    file = response.json()["files"][0]
    assert [column["name"] for column in file["columns"]] == ["id", "note", "shape"]
    assert len(file["rows"]) == count


def test_preview_formats_parquet_binary_geometry_without_changing_export(
    client, generation
):
    # Define a binary geometry output and a large integer that JavaScript cannot represent exactly.
    file = generation.template.definition["files"][0]
    schema = pa.schema(
        [
            pa.field("id", pa.int64()),
            pa.field("note", pa.string()),
            pa.field("shape", pa.binary()),
        ]
    )
    file.update(
        filename="pipes.parquet",
        format="parquet",
        source_schema={
            "arrow_ipc_base64": base64.b64encode(
                schema.serialize().to_pybytes()
            ).decode()
        },
    )
    file["columns"][0]["value_type"] = "integer"
    file["columns"][2]["rule"]["encoding"] = "wkb"
    generation.template.save()
    Entity.objects.create(
        generation=generation,
        file="pipes.parquet",
        attributes={"id": 9007199254740993, "note": ""},
        geometry=GEOSGeometry("SRID=4326;LINESTRING(139.70 35.60,139.71 35.61)"),
    )

    # Retrieve both representations of the generated record.
    response = client.get(f"/api/generations/{generation.id}/preview/")
    exported = client.get(f"/api/generations/{generation.id}/export/")

    # Verify that binary geometry is readable hexadecimal and integer precision is preserved.
    assert response.status_code == 200
    row = response.json()["files"][0]["rows"][0]
    assert row[:2] == ["9007199254740993", ""]
    try:
        with ZipFile(io.BytesIO(b"".join(exported.streaming_content))) as archive:
            record = pq.read_table(
                io.BytesIO(archive.read("pipes.parquet"))
            ).to_pylist()[0]
            assert row[2] == "0x" + record["shape"].hex()
    finally:
        exported.close()


@pytest.mark.parametrize(
    "status",
    [
        pytest.param("queued", id="queued"),
        pytest.param("generating", id="generating"),
        pytest.param("failed", id="failed"),
    ],
)
def test_preview_requires_successful_generation(client, generation, status):
    # Set the generation to an unavailable state.
    generation.status = status
    generation.save()

    # Request a sample before successful completion.
    response = client.get(f"/api/generations/{generation.id}/preview/")

    # Verify that partial or failed results are unavailable.
    assert response.status_code == 409


def test_preview_returns_not_found_for_missing_generation(client):
    # Request a sample for a generation that does not exist.
    response = client.get(f"/api/generations/{uuid4()}/preview/")

    # Verify that no sample is returned.
    assert response.status_code == 404


def test_preview_reports_invalid_sample_values(client, generation):
    # Save a record with a missing required attribute.
    Entity.objects.create(
        generation=generation,
        file="pipes.csv",
        attributes={},
        geometry=GEOSGeometry("SRID=4326;LINESTRING(139.70 35.60,139.71 35.61)"),
    )

    # Request a sample of the invalid saved record.
    response = client.get(f"/api/generations/{generation.id}/preview/")

    # Verify that the failing file and column are identified.
    assert response.status_code == 422
    assert "pipes.csv: id" in response.json()["detail"]
