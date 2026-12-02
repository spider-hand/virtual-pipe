import base64
import io
import json
from decimal import Decimal
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from pipesets.template import load_samples, parse_csv, parse_parquet
from pipesets.tests.template_helpers import stored_file


@pytest.mark.parametrize(
    "encoding",
    [
        pytest.param("utf-8", id="utf8-is-accepted"),
        pytest.param("utf-8-sig", id="utf8-bom-is-accepted"),
        pytest.param("cp932", id="cp932-is-accepted"),
    ],
)
def test_csv_samples_preserve_cell_text_and_multiline_values(encoding):
    # Read a CSV with Japanese text and multiline values using the selected encoding.
    names, rows, count, schema = parse_csv(
        '番号,値,備考\r\n0001,12345678901234567890.123,"日本語\r\nメモ"\r\n0002,,\r\n'.encode(
            encoding
        )
    )

    # Verify: CSV parsing preserves leading zeros, precise numbers, Japanese text, and embedded newlines.
    assert names == ["番号", "値", "備考"]
    assert rows == [
        ["0001", "12345678901234567890.123", "日本語\r\nメモ"],
        ["0002", None, None],
    ]
    assert count == 2
    assert schema is None


@pytest.mark.parametrize(
    "count",
    [
        pytest.param(0, id="empty-file-has-no-samples"),
        pytest.param(100, id="sample-limit-is-included"),
        pytest.param(101, id="sample-limit-is-exceeded"),
    ],
)
def test_csv_samples_limit_submitted_rows_and_retain_total_count(count):
    # Read a CSV containing the selected number of rows around the sample limit.
    _, rows, actual_count, _ = parse_csv(("id\n" + "0001\n" * count).encode())

    # Verify: The sample contains at most 100 rows while the total count includes every row.
    assert actual_count == count
    assert rows == [["0001"]] * min(count, 100)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"id,name\n1\n", id="missing-cell-is-rejected"),
        pytest.param(b'id\n"unclosed\n', id="unclosed-quote-is-rejected"),
    ],
)
def test_malformed_csv_is_rejected(data):
    # Verify: Reading the malformed CSV raises a parsing error.
    with pytest.raises((ValueError, __import__("csv").Error)):
        parse_csv(data)


def test_parquet_samples_include_text_values_nulls_binary_and_schema():
    # Create Parquet data with precise decimals, timestamps, binary values, and nulls.
    schema = pa.schema(
        [
            pa.field("amount", pa.decimal128(30, 9)),
            pa.field("time", pa.timestamp("ns", tz="Asia/Tokyo")),
            pa.field("geometry", pa.binary()),
            pa.field("missing", pa.string()),
        ],
        metadata={
            b"geo": json.dumps(
                {
                    "version": "1.1.0",
                    "primary_column": "geometry",
                    "columns": {
                        "geometry": {
                            "encoding": "WKB",
                            "geometry_types": ["Point"],
                            "bbox": [0, 0, 1, 1],
                        }
                    },
                }
            ).encode()
        },
    )
    table = pa.Table.from_arrays(
        [
            pa.array(
                [Decimal("12345678901234567890.123456789")], type=schema.field(0).type
            ),
            pa.array([1], type=schema.field(1).type),
            pa.array([b"\x00\xff"]),
            pa.array([None], type=pa.string()),
        ],
        schema=schema,
    )
    output = io.BytesIO()
    pq.write_table(table, output)

    # Read the Parquet sample.
    names, rows, count, source = parse_parquet(output.getvalue())

    # Verify: Parquet samples retain text representations, nulls, binary encoding, and source schema.
    assert names == schema.names
    assert rows[0][0] == "12345678901234567890.123456789"
    assert rows[0][1].startswith("1970-01-01 09:00:00")
    assert rows[0][2:] == [{"encoding": "hex", "value": "00ff"}, None]
    assert count == 1
    assert source["metadata"]
    assert source["arrow_ipc_base64"]
    restored = pa.ipc.read_schema(
        pa.BufferReader(base64.b64decode(source["arrow_ipc_base64"]))
    )
    expected_geo = json.loads(schema.metadata[b"geo"])
    assert source["geo"] == expected_geo
    assert restored.metadata is None
    assert (
        json.loads(base64.b64decode(source["metadata"][0]["value_base64"]))
        == expected_geo
    )
    assert restored.equals(schema, check_metadata=False)


@pytest.mark.parametrize(
    "count",
    [
        pytest.param(0, id="empty-file-has-no-samples"),
        pytest.param(100, id="sample-limit-is-included"),
        pytest.param(101, id="sample-limit-is-exceeded"),
    ],
)
def test_parquet_samples_limit_rows_and_retain_total_count(count):
    # Create a Parquet file with the selected number of rows.
    output = io.BytesIO()
    pq.write_table(pa.table({"id": range(count)}), output)

    # Read the Parquet sample.
    _, rows, total, _ = parse_parquet(output.getvalue())

    # Verify: The sample contains at most 100 rows while the total count includes every row.
    assert total == count
    assert rows == [[str(index)] for index in range(min(count, 100))]


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"", id="empty-file-is-rejected"),
        pytest.param(b"a,a\n1,2\n", id="duplicate-columns-are-rejected"),
        pytest.param(b"a,\n1,2\n", id="unnamed-column-is-rejected"),
    ],
)
def test_files_without_unique_nonempty_columns_are_rejected(template_storage, data):
    # Store a sample with missing or unusable column headers.
    template = SimpleNamespace(id="test", file_count=1)
    body = stored_file(template_storage, template, "sample.csv", data)

    # Verify: Loading the invalid sample raises ValueError and closes its storage stream.
    with pytest.raises(ValueError):
        load_samples(template)

    # Verify that the rejected sample stream is closed.
    assert body.closed


@pytest.mark.parametrize(
    "limit",
    [
        pytest.param("file", id="per-file-size-is-limited"),
        pytest.param("total", id="total-size-is-limited"),
        pytest.param("input", id="input-size-is-limited"),
        pytest.param("download", id="downloaded-size-is-limited"),
        pytest.param("count", id="file-count-is-limited"),
    ],
)
def test_sample_resource_limits_are_enforced(template_storage, monkeypatch, limit):
    # Store a sample and lower the selected resource limit.
    template = SimpleNamespace(id="test", file_count=1)
    stored_file(template_storage, template, "sample.csv", b"id\n0001\n")
    if limit == "count":
        template.file_count = 2
    elif limit == "download":
        stored_file(template_storage, template, "sample.csv", b"id\n0001\n", size=1)
        monkeypatch.setattr("pipesets.template.MAX_FILE_BYTES", 4)
    else:
        key = {
            "file": "MAX_FILE_BYTES",
            "total": "MAX_TOTAL_BYTES",
            "input": "MAX_INPUT_BYTES",
        }[limit]
        monkeypatch.setattr(f"pipesets.template.{key}", 4)

    # Verify: Loading samples beyond the selected resource limit raises ValueError.
    with pytest.raises(ValueError):
        load_samples(template)

    template_storage.delete_object.assert_not_called()


@pytest.mark.parametrize(
    "format",
    [
        pytest.param("csv", id="header-only-csv"),
        pytest.param("parquet", id="schema-only-parquet"),
    ],
)
def test_samples_without_data_rows_are_rejected(template_storage, format):
    # Store a file with column definitions but no data rows.
    template = SimpleNamespace(id="test", file_count=1)
    output = io.BytesIO()
    if format == "parquet":
        pq.write_table(pa.table({"id": pa.array([], type=pa.string())}), output)

    data = output.getvalue() if format == "parquet" else b"id\n"
    stored_file(template_storage, template, f"sample.{format}", data)

    # Verify that sample loading rejects missing data before analysis.
    with pytest.raises(ValueError, match="at least one row"):
        load_samples(template)


def test_csv_samples_distinguish_null_from_empty_strings():
    # Read null, quoted empty text, and whitespace in one CSV row.
    _, rows, _, _ = parse_csv(b'id,missing,empty,space\n1,,"", \n')

    # Verify that null, empty text, and whitespace remain distinct.
    assert rows == [["1", None, "", " "]]
