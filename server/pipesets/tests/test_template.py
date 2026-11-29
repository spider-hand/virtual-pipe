import io
from decimal import Decimal
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from pipesets.template import load_samples, parse_csv, parse_parquet
from pipesets.tests.template_helpers import stored_file


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp932"])
def test_csv_samples_preserve_cell_text_and_multiline_values(encoding):
    names, rows, count, schema = parse_csv(
        '番号,値,備考\r\n0001,12345678901234567890.123,"日本語\r\nメモ"\r\n0002,,\r\n'.encode(
            encoding
        )
    )

    assert names == ["番号", "値", "備考"]
    assert rows == [
        ["0001", "12345678901234567890.123", "日本語\r\nメモ"],
        ["0002", "", ""],
    ]
    assert count == 2
    assert schema is None


@pytest.mark.parametrize("count", [0, 100, 101])
def test_csv_samples_limit_submitted_rows_and_retain_total_count(count):
    _, rows, actual_count, _ = parse_csv(("id\n" + "0001\n" * count).encode())

    assert actual_count == count
    assert rows == [["0001"]] * min(count, 100)


@pytest.mark.parametrize("data", [b"id,name\n1\n", b'id\n"unclosed\n'])
def test_malformed_csv_is_rejected(data):
    with pytest.raises((ValueError, __import__("csv").Error)):
        parse_csv(data)


def test_parquet_samples_include_text_values_nulls_binary_and_schema():
    schema = pa.schema(
        [
            pa.field("amount", pa.decimal128(30, 9)),
            pa.field("time", pa.timestamp("ns", tz="Asia/Tokyo")),
            pa.field("geometry", pa.binary()),
            pa.field("missing", pa.string()),
        ],
        metadata={b"geo": b'{"crs":"EPSG:4326"}'},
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

    names, rows, count, source = parse_parquet(output.getvalue())

    assert names == schema.names
    assert rows[0][0] == "12345678901234567890.123456789"
    assert rows[0][1].startswith("1970-01-01 09:00:00")
    assert rows[0][2:] == [{"encoding": "hex", "value": "00ff"}, None]
    assert count == 1
    assert source["metadata"]
    assert source["arrow_ipc_base64"]


@pytest.mark.parametrize("count", [0, 100, 101])
def test_parquet_samples_limit_rows_and_retain_total_count(count):
    output = io.BytesIO()
    pq.write_table(pa.table({"id": range(count)}), output)

    _, rows, total, _ = parse_parquet(output.getvalue())

    assert total == count
    assert rows == [[str(index)] for index in range(min(count, 100))]


@pytest.mark.parametrize("data", [b"", b"a,a\n1,2\n", b"a,\n1,2\n"])
def test_files_without_unique_nonempty_columns_are_rejected(template_storage, data):
    template = SimpleNamespace(id="test", file_count=1)
    body = stored_file(template_storage, template, "sample.csv", data)
    with pytest.raises(ValueError):
        load_samples(template)

    assert body.closed


@pytest.mark.parametrize("limit", ["file", "total", "input", "download", "count"])
def test_sample_resource_limits_are_enforced(template_storage, monkeypatch, limit):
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

    with pytest.raises(ValueError):
        load_samples(template)

    template_storage.delete_object.assert_not_called()
