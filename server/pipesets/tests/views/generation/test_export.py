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


def save_geoparquet_file(generation, geo):
    file = spatial_file("roads.parquet", encoding="wkb")
    file["metadata"] = {"geo": json.dumps(geo)}
    schema = pa.schema(
        [("id", pa.string()), ("shape", pa.binary())],
        metadata={b"pandas": b"old index"},
    )
    file["source_schema"] = source_schema(schema)
    save_files(generation, [file])
    return file


@pytest.fixture
def geo():
    return {
        "version": "1.1.0",
        "primary_column": "shape",
        "columns": {
            "shape": {
                "encoding": "WKB",
                "geometry_types": ["LineString"],
                "bbox": [0, 0, 1, 1],
            }
        },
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
    generation, monkeypatch, caplog
):
    # Save related CSV and Parquet entities with precise values and an unrelated generation, using single-row batches.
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

    # Request the generated dataset archive.
    response = export(generation)

    # Verify: The ZIP preserves filenames, column order, related values, and Parquet types without unrelated entities.
    assert response["Content-Type"] == "application/zip"
    assert (
        response["Content-Disposition"]
        == "attachment; filename*=utf-8''%E7%94%9F%E6%88%90%E3%83%87%E3%83%BC%E3%82%BF.zip"
    )
    assert response["Cache-Control"] == "no-store"
    assert not caplog.records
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
    "crs",
    [
        pytest.param(None, id="omitted-crs-uses-longitude-latitude"),
        pytest.param(
            {
                "type": "GeographicCRS",
                "name": "WGS 84",
                "datum": {
                    "type": "GeodeticReferenceFrame",
                    "name": "World Geodetic System 1984",
                    "ellipsoid": {
                        "name": "WGS 84",
                        "semi_major_axis": 6378137,
                        "inverse_flattening": 298.257223563,
                    },
                },
                "coordinate_system": {
                    "subtype": "ellipsoidal",
                    "axis": [
                        {
                            "name": "Latitude",
                            "abbreviation": "Lat",
                            "direction": "north",
                            "unit": "degree",
                        },
                        {
                            "name": "Longitude",
                            "abbreviation": "Lon",
                            "direction": "east",
                            "unit": "degree",
                        },
                    ],
                },
                "id": {"authority": "EPSG", "code": 4326},
            },
            id="projjson-crs-is-preserved",
        ),
    ],
)
def test_export_preserves_geo_metadata_and_replaces_source_bounds(
    generation, geo, crs, monkeypatch
):
    # Save generated geometry across multiple batches, with source bounds from another area.
    monkeypatch.setattr("pipesets.dataset_export.BATCH_SIZE", 1)
    if crs is not None:
        geo["columns"]["shape"]["crs"] = crs

    file = save_geoparquet_file(generation, geo)
    originals = [
        GEOSGeometry("SRID=4326;LINESTRING(139.70 35.60,139.71 35.61)"),
        GEOSGeometry("SRID=4326;LINESTRING(139.72 35.62,139.73 35.63)"),
    ]
    for original in originals:
        entity(generation, filename=file["filename"], geometry=original)

    # Request the generated dataset archive.
    with archive(export(generation)) as output:
        table = pq.read_table(pa.BufferReader(output.read(file["filename"])))

    # Verify: Geo metadata and WKB are preserved, using actual output bounds and the metadata CRS.
    expected = json.loads(json.dumps(geo))
    expected["columns"]["shape"]["bbox"] = [139.70, 35.60, 139.73, 35.63]
    assert json.loads(table.schema.metadata[b"geo"]) == expected
    assert b"pandas" not in table.schema.metadata
    assert table.schema.field("shape").type == pa.binary()
    for row, original in zip(table.to_pylist(), originals, strict=True):
        assert GEOSGeometry(memoryview(row["shape"])).equals_exact(original, 1e-9)


@pytest.mark.parametrize(
    "has_null_row",
    [
        pytest.param(False, id="empty-file-has-no-bounds"),
        pytest.param(True, id="all-null-geometry-has-no-bounds"),
    ],
)
def test_export_omits_geo_bounds_without_geometry(generation, geo, has_null_row):
    # Save a nullable geometry file with no non-null geometry.
    file = save_geoparquet_file(generation, geo)
    file["columns"][1]["nullable"] = True
    save_files(generation, [file])
    if has_null_row:
        Entity.objects.create(
            generation=generation, file=file["filename"], attributes={"id": "1"}
        )

    # Request the generated dataset archive.
    with archive(export(generation)) as output:
        table = pq.read_table(pa.BufferReader(output.read(file["filename"])))

    # Verify: Geo declarations survive without stale or fabricated bounds.
    geo["columns"]["shape"].pop("bbox")
    assert json.loads(table.schema.metadata[b"geo"]) == geo
    assert table.num_rows == int(has_null_row)


def test_export_honors_geo_polygon_orientation(generation, geo):
    # Save a clockwise exterior and counterclockwise hole with the opposite geo declaration.
    geo["columns"]["shape"].update(
        {"geometry_types": ["Polygon"], "orientation": "counterclockwise"}
    )
    file = save_geoparquet_file(generation, geo)
    file["columns"][1]["rule"]["type"] = "Polygon"
    save_files(generation, [file])
    original = GEOSGeometry(
        "SRID=4326;POLYGON((139 35,139 36,140 36,140 35,139 35),"
        "(139.2 35.2,139.8 35.2,139.8 35.8,139.2 35.8,139.2 35.2))"
    )
    saved = entity(generation, filename=file["filename"], geometry=original)

    # Request the generated dataset archive.
    with archive(export(generation)) as output:
        table = pq.read_table(pa.BufferReader(output.read(file["filename"])))

    # Verify: Exported rings honor the declaration while the stored polygon remains unchanged.
    polygon = GEOSGeometry(memoryview(table.column("shape")[0].as_py()))
    assert polygon.shell.is_counterclockwise
    assert not polygon[1].is_counterclockwise
    assert polygon.equals(original)
    saved.refresh_from_db()
    assert saved.geometry.equals_exact(original, 1e-12)


@pytest.mark.parametrize(
    "setting,value",
    [
        pytest.param("crs", None, id="unknown-crs-is-rejected"),
        pytest.param("encoding", "point", id="unsupported-encoding-is-rejected"),
        pytest.param(
            "geometry_types", ["LineString Z"], id="unsupported-dimension-is-rejected"
        ),
        pytest.param("covering", {"bbox": {}}, id="unsupported-covering-is-rejected"),
    ],
)
def test_export_rejects_geo_metadata_that_cannot_be_reproduced(
    generation, geo, setting, value
):
    # Save source metadata that the generated geometry cannot satisfy.
    geo["columns"]["shape"][setting] = value
    file = save_geoparquet_file(generation, geo)
    entity(generation, filename=file["filename"])

    # Request the generated dataset archive.
    response = export(generation)

    # Verify: An explicit error identifies the file instead of exporting contradictory metadata.
    assert response.status_code == 422
    assert file["filename"] in response.json()["detail"]


@pytest.mark.parametrize(
    "kind,wkt",
    [
        pytest.param("Point", "POINT(139.70 35.60)", id="point-geometry-is-restored"),
        pytest.param(
            "LineString",
            "LINESTRING(139.70 35.60,139.71 35.61)",
            id="line-geometry-is-restored",
        ),
        pytest.param(
            "MultiLineString",
            "MULTILINESTRING((139.70 35.60,139.71 35.61))",
            id="multiline-geometry-is-restored",
        ),
        pytest.param(
            "Polygon",
            "POLYGON((139.70 35.60,139.71 35.60,139.71 35.61,139.70 35.60))",
            id="polygon-geometry-is-restored",
        ),
    ],
)
@pytest.mark.parametrize(
    "format,encoding",
    [
        pytest.param("csv", "wkt", id="csv-wkt"),
        pytest.param("csv", "ewkt", id="csv-ewkt"),
        pytest.param("csv", "hex_wkb", id="csv-hex-wkb"),
        pytest.param("csv", "geojson", id="csv-geojson"),
        pytest.param("parquet", "wkt", id="parquet-wkt"),
        pytest.param("parquet", "ewkt", id="parquet-ewkt"),
        pytest.param("parquet", "wkb", id="parquet-wkb"),
        pytest.param("parquet", "hex_wkb", id="parquet-hex-wkb"),
        pytest.param("parquet", "geojson", id="parquet-geojson"),
    ],
)
def test_export_restores_geometry_representation_and_crs_without_changing_entities(
    generation, kind, wkt, encoding, format
):
    # Save the selected geometry with its original CRS and requested export encoding.
    file = spatial_file(f"geometry.{format}", kind, encoding)
    dtype = pa.binary() if encoding == "wkb" else pa.string()
    if format == "parquet":
        file["source_schema"] = source_schema(
            pa.schema([("id", pa.string()), ("shape", dtype)])
        )
    save_files(generation, [file])
    original = GEOSGeometry(wkt, srid=4326)
    saved = entity(generation, file["filename"], geometry=original)

    # Request the generated dataset archive.
    with archive(export(generation)) as output:
        if format == "csv":
            value = csv_rows(output, file["filename"])[1][1]
        else:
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

    # Verify: Exported geometry matches the requested CRS and the stored geometry remains unchanged.
    assert restored.geom_type == kind
    assert restored.equals_exact(original.transform(6677, clone=True), 1e-7)
    saved.refresh_from_db()
    assert saved.geometry.equals_exact(original, 1e-12)


@pytest.mark.parametrize(
    "format",
    [
        pytest.param("csv", id="csv-representation-is-preserved"),
        pytest.param("parquet", id="parquet-representation-is-preserved"),
    ],
)
def test_export_distinguishes_null_and_empty_strings(generation, format):
    # Save one null and one empty string, with nullable geometry, in the selected format.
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

    # Request the generated dataset archive.
    with archive(export(generation)) as output:
        # Verify that both export formats distinguish null from empty text.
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


@pytest.mark.parametrize(
    "format",
    [
        pytest.param("csv", id="csv-representation-is-preserved"),
        pytest.param("parquet", id="parquet-representation-is-preserved"),
    ],
)
def test_export_includes_empty_files_with_their_schema(generation, format):
    # Define an empty spatial file with the selected export format and schema.
    file = spatial_file(f"empty.{format}")
    schema = pa.schema([("id", pa.string()), ("shape", pa.string())])
    if format == "parquet":
        file["source_schema"] = source_schema(schema)
    save_files(generation, [file])

    # Request the generated dataset archive.
    with archive(export(generation)) as output:
        # Verify that the empty file retains its columns and, for Parquet, its schema.
        if format == "csv":
            assert csv_rows(output, file["filename"]) == [["id", "shape"]]
        else:
            table = pq.read_table(pa.BufferReader(output.read(file["filename"])))
            assert table.num_rows == 0
            assert table.schema.equals(schema)


@pytest.mark.parametrize(
    "status",
    [
        pytest.param("queued", id="queued-generation-is-not-exportable"),
        pytest.param("generating", id="running-generation-is-not-exportable"),
        pytest.param("failed", id="failed-generation-is-not-exportable"),
    ],
)
def test_export_requires_successful_generation(generation, status):
    # Move the generation into the selected unfinished or failed state.
    generation.status = status
    generation.save()

    # Request the generated dataset archive.
    response = export(generation)

    # Verify: The export request returns 409 for an unfinished or failed generation.
    assert response.status_code == 409


def test_export_returns_not_found_for_a_missing_generation():
    # Fetch an archive for a generation ID that does not exist.
    response = APIClient().get(f"/api/generations/{uuid4()}/export/")

    # Verify: The export request returns 404.
    assert response.status_code == 404


@pytest.mark.parametrize(
    "filename",
    [
        pytest.param("../roads.csv", id="parent-path-is-rejected"),
        pytest.param("/roads.csv", id="absolute-path-is-rejected"),
        pytest.param("a\\roads.csv", id="backslash-path-is-rejected"),
        pytest.param("roads\n.csv", id="newline-in-filename-is-rejected"),
        pytest.param("roads.txt", id="unsupported-format-is-rejected"),
    ],
)
def test_export_rejects_unsafe_or_unsupported_names(generation, filename):
    # Save a file definition with the selected unsafe or unsupported filename.
    file = spatial_file(filename)
    save_files(generation, [file])

    # Request the generated dataset archive.
    response = export(generation)

    # Verify: The export request returns 422 for the invalid filename.
    assert response.status_code == 422


def test_export_rejects_duplicate_filenames(generation):
    # Save two file definitions with the same filename.
    save_files(generation, [spatial_file(), spatial_file()])

    # Request the generated dataset archive.
    response = export(generation)

    # Verify: The export request returns 422 for duplicate filenames.
    assert response.status_code == 422


@pytest.mark.parametrize(
    "change",
    [
        pytest.param("missing_attribute", id="missing-attribute-aborts-archive"),
        pytest.param("null_attribute", id="null-required-attribute-aborts-archive"),
        pytest.param("raw_wkb", id="raw-wkb-attribute-aborts-archive"),
        pytest.param("invalid_crs", id="invalid-crs-aborts-archive"),
        pytest.param("wrong_geometry", id="mismatched-geometry-aborts-archive"),
        pytest.param("format_mismatch", id="mismatched-format-aborts-archive"),
        pytest.param("unknown_file", id="unknown-entity-file-aborts-archive"),
        pytest.param("missing_schema", id="missing-parquet-schema-aborts-archive"),
        pytest.param("invalid_definition", id="invalid-definition-aborts-archive"),
    ],
)
def test_export_reports_invalid_saved_data_without_returning_a_partial_zip(
    generation, change
):
    # Corrupt the selected saved attribute, geometry, or file definition.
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

    # Request the generated dataset archive.
    response = export(generation)

    # Verify: The request returns a JSON error identifying invalid data instead of a partial archive.
    assert response.status_code == 422
    assert response["Content-Type"] == "application/json"
    assert response.json()["detail"]
    if change in {"missing_attribute", "null_attribute"}:
        assert "管路.csv: id" in response.json()["detail"]


@pytest.mark.parametrize(
    "dtype,value",
    [
        pytest.param(pa.int8(), 128, id="signed-integer-overflow-is-rejected"),
        pytest.param(pa.uint8(), -1, id="negative-unsigned-integer-is-rejected"),
        pytest.param(
            pa.decimal128(3, 1), "99.99", id="rounded-decimal-overflow-is-rejected"
        ),
        pytest.param(pa.float32(), "1e40", id="float32-overflow-is-rejected"),
        pytest.param(
            pa.float64(),
            "1e400",
            id="float64-overflow-is-rejected",
        ),
        pytest.param(
            pa.list_(pa.string()), "unsupported", id="unsupported-list-type-is-rejected"
        ),
    ],
)
def test_export_rejects_out_of_range_or_unsupported_parquet_values(
    generation, dtype, value
):
    # Save a value outside the requested Parquet type's range or supported types.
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

    # Request the generated dataset archive.
    response = export(generation)

    # Verify: The request returns 422 identifying the file and column that cannot be exported.
    assert response.status_code == 422
    assert "roads.parquet" in response.json()["detail"]
    assert "amount" in response.json()["detail"]


@pytest.mark.parametrize(
    "dtype,value,expected",
    [
        pytest.param(
            pa.decimal128(3, 1), "1.23", Decimal("1.2"), id="decimal-rounds-down"
        ),
        pytest.param(
            pa.decimal128(3, 1), "1.26", Decimal("1.3"), id="decimal-rounds-up"
        ),
        pytest.param(
            pa.decimal256(76, 1),
            "123456789012345678901234567890123456789.26",
            Decimal("123456789012345678901234567890123456789.3"),
            id="wide-decimal-retains-significant-digits",
        ),
        pytest.param(
            pa.float32(),
            "1.23456789",
            1.2345678806304932,
            id="float32-rounds-to-source-type",
        ),
        pytest.param(
            pa.float64(),
            "12345678901234567890.12",
            1.2345678901234567e19,
            id="float64-rounds-to-source-type",
        ),
    ],
)
def test_export_rounds_parquet_values_and_warns(
    generation, caplog, dtype, value, expected
):
    # Save a decimal requiring rounding to the source Parquet column's precision.
    file = spatial_file("roads.parquet")
    file["columns"].append(
        column("amount", "decimal", {"kind": "choices", "values": [value]})
    )
    file["source_schema"] = source_schema(
        pa.schema([("id", pa.string()), ("shape", pa.string()), ("amount", dtype)])
    )
    save_files(generation, [file])
    entity(generation, file["filename"], attributes={"id": "1", "amount": value})

    # Request the generated dataset archive.
    response = export(generation)

    # Verify that export succeeds with the rounded value and a warning identifying the conversion.
    with archive(response) as output:
        table = pq.read_table(pa.BufferReader(output.read(file["filename"])))
        assert table.schema.field("amount").type == dtype
        assert table.column("amount").to_pylist() == [expected]

    assert len(caplog.records) == 1
    warning = caplog.records[0]
    assert warning.levelname == "WARNING"
    assert warning.name == "pipesets.dataset_export"
    assert "Rounded numeric value for roads.parquet: amount" in warning.message
    assert f"from {value} to {expected}" in warning.message

    # Request the preview of the same saved dataset.
    response = APIClient().get(f"/api/generations/{generation.id}/preview/")

    # Verify that the preview uses the exported, rounded representation.
    assert response.status_code == 200
    assert response.json()["files"][0]["rows"][0][-1] == str(expected)


def test_failed_export_releases_the_temporary_archive(generation):
    # Save an entity with missing attributes and track the temporary archive.
    entity(generation, attributes={})
    temporary = TemporaryFile()

    with patch("pipesets.dataset_export.TemporaryFile", return_value=temporary):
        # Request the generated dataset archive.
        response = export(generation)

        # Verify: The invalid export returns 422 and closes its temporary archive.
        assert response.status_code == 422

    # Verify that the temporary archive is closed after the export failure.
    assert temporary.closed


@pytest.mark.parametrize(
    "format,dtype,value_type,value",
    [
        pytest.param("csv", None, "null", None, id="csv-null"),
        pytest.param("parquet", pa.null(), "null", None, id="parquet-null-type"),
        pytest.param(
            "parquet", pa.string(), "null", None, id="parquet-source-string-type"
        ),
        pytest.param("csv", None, "empty", "", id="csv-empty-text"),
        pytest.param("parquet", pa.string(), "empty", "", id="parquet-empty-text"),
    ],
)
def test_constant_empty_columns_are_exported_and_previewed(
    generation, format, dtype, value_type, value
):
    # Store an entity with a constant empty column in the selected source format.
    file = spatial_file(f"roads.{format}")
    file["columns"].append(column("missing", value_type, None, nullable=True))
    if format == "parquet":
        file["source_schema"] = source_schema(
            pa.schema(
                [
                    ("id", pa.string()),
                    ("shape", pa.string()),
                    ("missing", dtype),
                ]
            )
        )

    save_files(generation, [file])
    entity(generation, file["filename"], attributes={"id": "1", "missing": value})

    # Export the saved dataset.
    with archive(export(generation)) as output:
        # Verify that the constant value and source Parquet type are retained.
        if format == "csv":
            assert csv_rows(output, file["filename"])[1][2] == value
        else:
            table = pq.read_table(pa.BufferReader(output.read(file["filename"])))
            assert table.schema.field("missing").type == dtype
            assert table.column("missing").to_pylist() == [value]

    # Request the preview for the same dataset.
    response = APIClient().get(f"/api/generations/{generation.id}/preview/")

    # Verify that the preview exposes the declared type and constant value.
    assert response.status_code == 200
    preview = response.json()["files"][0]
    assert preview["columns"][-1] == {"name": "missing", "value_type": value_type}
    assert preview["rows"][0][-1] == value
