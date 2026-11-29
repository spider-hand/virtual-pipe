import base64
import csv
import io
import json
from datetime import date, datetime
from decimal import Decimal
from tempfile import TemporaryFile
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from django.contrib.gis.geos import GEOSGeometry
from rest_framework.test import APIClient

from pipesets.models import Entity, Generation, Template

pytestmark = pytest.mark.django_db(transaction=True)


def column(name, value_type, rule, nullable=False):
    return {"name": name, "value_type": value_type, "rule": rule, "nullable": nullable}


def source_schema(schema):
    return {
        "arrow_ipc_base64": base64.b64encode(schema.serialize().to_pybytes()).decode(
            "ascii"
        )
    }


def spatial_file(
    filename="管路.csv", kind="LineString", encoding="wkt", crs="EPSG:6677"
):
    return {
        "filename": filename,
        "format": filename.rsplit(".", 1)[-1].lower(),
        "primary_key": "id",
        "source_schema": None,
        "columns": [
            column("id", "string", {"kind": "sequence"}),
            column(
                "shape",
                "geometry",
                {"kind": "geometry", "type": kind, "encoding": encoding, "crs": crs},
            ),
        ],
    }


@pytest.fixture
def generation():
    template = Template.objects.create(
        name="Export sample",
        file_count=1,
        status="succeeded",
        definition={"files": [spatial_file()]},
    )
    return Generation.objects.create(
        name="生成データ", template=template, district_id="13101", status="succeeded"
    )


def save_files(generation, files):
    generation.template.definition = {"files": files}
    generation.template.save()


def entity(generation, filename="管路.csv", attributes=None, geometry=None):
    return Entity.objects.create(
        generation=generation,
        file=filename,
        attributes={"id": "0001"} if attributes is None else attributes,
        geometry=geometry
        or GEOSGeometry("SRID=4326;LINESTRING(139.70 35.60,139.71 35.61)"),
    )


def export(generation):
    return APIClient().get(f"/api/generations/{generation.id}/export/")


def archive(response):
    assert response.status_code == 200
    try:
        return ZipFile(io.BytesIO(b"".join(response.streaming_content)))
    finally:
        response.close()


def csv_rows(output, filename):
    return list(
        csv.reader(
            io.StringIO(output.read(filename).decode("utf-8"), newline=""),
            quoting=csv.QUOTE_NOTNULL,
        )
    )


def test_export_preserves_related_files_names_columns_values_and_parquet_types(
    generation, monkeypatch
):
    monkeypatch.setattr("pipesets.dataset_export.BATCH_SIZE", 1)
    roads = spatial_file()
    roads["columns"].append(
        column("note", "string", {"kind": "choices", "values": ["text"]})
    )
    details = {
        "filename": "点検.PARQUET",
        "format": "parquet",
        "primary_key": None,
        "columns": [
            column(
                "road_id",
                "string",
                {"kind": "foreign_key", "filename": roads["filename"], "column": "id"},
            ),
            column(
                "amount",
                "decimal",
                {
                    "kind": "decimal_range",
                    "min": "1.20",
                    "max": "999999999999999999999.99",
                    "scale": 2,
                },
            ),
            column(
                "day",
                "date",
                {"kind": "date_range", "min": "2026-01-01", "max": "2026-12-31"},
            ),
            column(
                "at",
                "timestamp",
                {
                    "kind": "timestamp_range",
                    "min": "2026-01-01T00:00:00+09:00",
                    "max": "2026-12-31T00:00:00+09:00",
                    "timezone": "Asia/Tokyo",
                },
            ),
            column("active", "boolean", {"kind": "boolean"}),
            column(
                "count", "integer", {"kind": "integer_range", "min": "0", "max": "100"}
            ),
        ],
    }
    schema = pa.schema(
        [
            pa.field("road_id", pa.string()),
            pa.field("amount", pa.decimal128(30, 2)),
            pa.field("day", pa.date32()),
            pa.field("at", pa.timestamp("ns", tz="Asia/Tokyo")),
            pa.field("active", pa.bool_()),
            pa.field("count", pa.uint16()),
        ],
        metadata={b"pandas": b"stale row information"},
    )
    details["source_schema"] = source_schema(schema)
    save_files(generation, [roads, details])
    note = '日本語,"引用"\n次の行'
    entity(generation, attributes={"id": "0001", "note": note})
    entity(generation, attributes={"id": "0002", "note": ""})
    for key in ["0001", "0002"]:
        Entity.objects.create(
            generation=generation,
            file=details["filename"],
            attributes={
                "road_id": key,
                "amount": "123456789012345678901.20",
                "day": "2026-11-30",
                "at": "2026-11-30T12:34:56+09:00",
                "active": True,
                "count": 12,
            },
        )
    other = Generation.objects.create(
        name="生成データ",
        template=generation.template,
        district_id="13101",
        status="succeeded",
    )
    entity(other, attributes={"id": "unrelated", "note": "excluded"})

    response = export(generation)

    assert response["Content-Type"] == "application/zip"
    assert (
        response["Content-Disposition"]
        == "attachment; filename*=utf-8''%E7%94%9F%E6%88%90%E3%83%87%E3%83%BC%E3%82%BF.zip"
    )
    assert response["Cache-Control"] == "no-store"
    with archive(response) as output:
        assert output.namelist() == [roads["filename"], details["filename"]]
        rows = csv_rows(output, roads["filename"])
        assert rows[0] == ["id", "shape", "note"]
        assert [row[0] for row in rows[1:]] == ["0001", "0002"]
        assert [row[2] for row in rows[1:]] == [note, ""]
        table = pq.read_table(pa.BufferReader(output.read(details["filename"])))
        assert table.schema.equals(schema.remove_metadata())
        assert table.schema.metadata is None
        assert table.to_pylist() == [
            {
                "road_id": key,
                "amount": Decimal("123456789012345678901.20"),
                "day": date(2026, 11, 30),
                "at": datetime.fromisoformat("2026-11-30T12:34:56+09:00"),
                "active": True,
                "count": 12,
            }
            for key in ["0001", "0002"]
        ]


@pytest.mark.parametrize(
    "kind,wkt",
    [
        ("Point", "POINT(139.70 35.60)"),
        ("LineString", "LINESTRING(139.70 35.60,139.71 35.61)"),
        ("Polygon", "POLYGON((139.70 35.60,139.71 35.60,139.71 35.61,139.70 35.60))"),
    ],
)
@pytest.mark.parametrize("encoding", ["wkt", "ewkt", "wkb", "hex_wkb", "geojson"])
def test_export_restores_geometry_representation_and_crs_without_changing_entities(
    generation, kind, wkt, encoding
):
    file = spatial_file("geometry.parquet", kind, encoding)
    dtype = pa.binary() if encoding == "wkb" else pa.string()
    file["source_schema"] = source_schema(
        pa.schema([("id", pa.string()), ("shape", dtype)])
    )
    save_files(generation, [file])
    original = GEOSGeometry(wkt, srid=4326)
    saved = entity(generation, file["filename"], geometry=original)

    with archive(export(generation)) as output:
        value = pq.read_table(
            pa.BufferReader(output.read(file["filename"]))
        ).to_pylist()[0]["shape"]

    if encoding == "wkb":
        restored = GEOSGeometry(memoryview(value), srid=6677)
    elif encoding == "hex_wkb":
        restored = GEOSGeometry(memoryview(bytes.fromhex(value)), srid=6677)
    elif encoding == "geojson":
        restored = GEOSGeometry(json.dumps(json.loads(value)))
        restored.srid = 6677
    else:
        restored = GEOSGeometry(value, srid=6677)
    assert restored.equals_exact(original.transform(6677, clone=True), 1e-7)
    saved.refresh_from_db()
    assert saved.geometry.equals_exact(original, 1e-12)


@pytest.mark.parametrize("format", ["csv", "parquet"])
def test_export_distinguishes_null_and_empty_strings(generation, format):
    file = spatial_file(f"roads.{format}")
    file["columns"].append(
        column("note", "string", {"kind": "choices", "values": ["x"]}, nullable=True)
    )
    file["columns"][1]["nullable"] = True
    if format == "parquet":
        file["source_schema"] = source_schema(
            pa.schema(
                [("id", pa.string()), ("shape", pa.string()), ("note", pa.string())]
            )
        )
    save_files(generation, [file])
    for key, value in [("1", None), ("2", "")]:
        Entity.objects.create(
            generation=generation,
            file=file["filename"],
            attributes={"id": key, "note": value},
        )

    with archive(export(generation)) as output:
        if format == "csv":
            assert csv_rows(output, file["filename"])[1:] == [
                ["1", None, None],
                ["2", None, ""],
            ]
        else:
            assert pq.read_table(
                pa.BufferReader(output.read(file["filename"]))
            ).to_pylist() == [
                {"id": "1", "shape": None, "note": None},
                {"id": "2", "shape": None, "note": ""},
            ]


@pytest.mark.parametrize("format", ["csv", "parquet"])
def test_export_includes_empty_files_with_their_schema(generation, format):
    file = spatial_file(f"empty.{format}")
    schema = pa.schema([("id", pa.string()), ("shape", pa.string())])
    if format == "parquet":
        file["source_schema"] = source_schema(schema)
    save_files(generation, [file])

    with archive(export(generation)) as output:
        if format == "csv":
            assert csv_rows(output, file["filename"]) == [["id", "shape"]]
        else:
            table = pq.read_table(pa.BufferReader(output.read(file["filename"])))
            assert table.num_rows == 0
            assert table.schema.equals(schema)


@pytest.mark.parametrize("status", ["queued", "generating", "failed"])
def test_export_requires_successful_generation(generation, status):
    generation.status = status
    generation.save()

    assert export(generation).status_code == 409


def test_export_returns_not_found_for_a_missing_generation():
    assert APIClient().get(f"/api/generations/{uuid4()}/export/").status_code == 404


@pytest.mark.parametrize(
    "filename",
    ["../roads.csv", "/roads.csv", "a\\roads.csv", "roads\n.csv", "roads.txt"],
)
def test_export_rejects_unsafe_or_unsupported_names(generation, filename):
    file = spatial_file(filename)
    save_files(generation, [file])

    assert export(generation).status_code == 422


def test_export_rejects_duplicate_filenames(generation):
    save_files(generation, [spatial_file(), spatial_file()])

    assert export(generation).status_code == 422


@pytest.mark.parametrize(
    "change",
    [
        "missing_attribute",
        "null_attribute",
        "raw_wkb",
        "invalid_crs",
        "wrong_geometry",
        "format_mismatch",
        "unknown_file",
        "missing_schema",
        "invalid_definition",
    ],
)
def test_export_reports_invalid_saved_data_without_returning_a_partial_zip(
    generation, change
):
    file = spatial_file()
    saved = entity(generation)
    if change == "missing_attribute":
        saved.attributes = {}
    elif change == "null_attribute":
        saved.attributes = {"id": None}
    elif change == "raw_wkb":
        file["columns"][1]["rule"]["encoding"] = "wkb"
    elif change == "invalid_crs":
        file["columns"][1]["rule"]["crs"] = "not a CRS"
    elif change == "wrong_geometry":
        saved.geometry = GEOSGeometry("SRID=4326;POINT(139 35)")
    elif change == "format_mismatch":
        file["format"] = "parquet"
    elif change == "unknown_file":
        saved.file = "extra.csv"
    elif change == "missing_schema":
        file["filename"] = "roads.parquet"
        file["format"] = "parquet"
        saved.file = file["filename"]
    elif change == "invalid_definition":
        file["columns"] = []
    saved.save()
    save_files(generation, [file])

    response = export(generation)

    assert response.status_code == 422
    assert response["Content-Type"] == "application/json"
    assert response.json()["detail"]
    if change in {"missing_attribute", "null_attribute"}:
        assert "管路.csv: id" in response.json()["detail"]


@pytest.mark.parametrize(
    "dtype,value",
    [
        (pa.int8(), 128),
        (pa.uint8(), -1),
        (pa.decimal128(3, 1), "1.23"),
        (pa.float32(), "1.23456789"),
        (pa.float64(), "12345678901234567890.12"),
        (pa.list_(pa.string()), "unsupported"),
    ],
)
def test_export_rejects_unsupported_parquet_values_instead_of_losing_precision(
    generation, dtype, value
):
    file = spatial_file("roads.parquet")
    value_type = "integer" if pa.types.is_integer(dtype) else "decimal"
    rule = (
        {"kind": "integer_range", "min": "0", "max": "1000"}
        if value_type == "integer"
        else {
            "kind": "decimal_range",
            "min": "0",
            "max": "99999999999999999999.99",
            "scale": 2,
        }
    )
    file["columns"].append(column("amount", value_type, rule))
    file["source_schema"] = source_schema(
        pa.schema([("id", pa.string()), ("shape", pa.string()), ("amount", dtype)])
    )
    save_files(generation, [file])
    entity(generation, file["filename"], attributes={"id": "1", "amount": value})

    response = export(generation)

    assert response.status_code == 422
    assert "roads.parquet" in response.json()["detail"]
    assert "amount" in response.json()["detail"]


def test_failed_export_releases_the_temporary_archive(generation):
    entity(generation, attributes={})
    temporary = TemporaryFile()

    with patch("pipesets.dataset_export.TemporaryFile", return_value=temporary):
        assert export(generation).status_code == 422

    assert temporary.closed
