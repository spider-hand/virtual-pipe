import io
from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from openai import APIConnectionError, APITimeoutError, RateLimitError
from pydantic import ValidationError

from pipesets.models import Template
from pipesets.models.template_contract import (
    ContractError,
    Inference,
    validate_inference,
)
from pipesets.tasks.template import analyze_template
from pipesets.template_analysis import PROMPT, AnalysisError, infer_template
from pipesets.utils.template import load_samples, parse_csv, parse_parquet


def column(name, value_type="string", rule=None):
    return {"name": name, "value_type": value_type, "nullable": False, "rule": rule}


@pytest.fixture
def samples():
    return [
        {
            "filename": "assets.csv",
            "format": "csv",
            "source_row_count": 1001,
            "source_schema": None,
            "column_names": ["id", "note", "created", "shape", "mystery"],
            "rows": [],
        },
        {
            "filename": "equipment.parquet",
            "format": "parquet",
            "source_row_count": 1,
            "source_schema": {"fields": []},
            "column_names": ["asset_id"],
            "rows": [["0001"]],
        },
    ]


@pytest.fixture
def result():
    return {
        "files": [
            {
                "filename": "assets.csv",
                "primary_key": "id",
                "columns": [
                    column(
                        "id",
                        rule={
                            "kind": "sequence",
                        },
                    ),
                    column(
                        "note",
                        rule={"kind": "faker", "provider": "text", "locale": "ja_JP"},
                    ),
                    column(
                        "created",
                        "timestamp",
                        {
                            "kind": "timestamp_range",
                            "min": "2026-01-01T00:00:00+09:00",
                            "max": "2026-01-02T00:00:00+09:00",
                            "timezone": "+09:00",
                        },
                    ),
                    column(
                        "shape",
                        "geometry",
                        {
                            "kind": "geometry",
                            "type": "Point",
                            "encoding": "wkt",
                            "crs": "EPSG:4326",
                        },
                    ),
                    column("mystery", rule={"kind": "choices", "values": ["a", "b"]}),
                ],
            },
            {
                "filename": "equipment.parquet",
                "primary_key": None,
                "columns": [
                    column(
                        "asset_id",
                        rule={
                            "kind": "foreign_key",
                            "filename": "assets.csv",
                            "column": "id",
                        },
                    )
                ],
            },
        ],
    }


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


@pytest.mark.parametrize("nullable", [False, True])
def test_analysis_combines_inferred_rules_with_trusted_source_metadata(
    samples, result, settings, nullable
):
    settings.OPENAI_API_KEY = "test-key"
    settings.OPENAI_MODEL = "gpt-6.1-sol"
    result["files"][0]["columns"][-1]["nullable"] = nullable

    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(result),
        model="gpt-6.1-sol",
        id="resp-test",
    )
    with patch("pipesets.template_analysis.OpenAI") as factory:
        client = factory.return_value.__enter__.return_value
        client.responses.parse.return_value = response
        definition, metadata = infer_template(samples)

    args = client.responses.parse.call_args.kwargs
    assert args["store"] is False
    assert args["model"] == "gpt-6.1-sol"
    assert args["instructions"] == PROMPT
    assert "JSON Schema:" not in args["instructions"]
    instructions = " ".join(args["instructions"].split())
    assert (
        "Prefer a concrete supported answer over unknown or null when a reasonable interpretation exists."
        in instructions
    )
    assert (
        "only when evidence is insufficient or no supported interpretation fits."
        in instructions
    )
    assert "first 100 rows per file" in instructions
    assert (
        "Determine nullable only from supplied rows: true if any cell is null or an empty string, false otherwise."
        in instructions
    )
    assert "Whitespace-only strings count as values" in instructions
    assert "For zero rows, use true for every column" in instructions
    assert (
        "Ignore Parquet nullability and possible values outside the sample"
        in instructions
    )
    assert "preserve its storage encoding" in instructions
    assert (
        "Preserve CRS explicitly supplied by SRID or metadata; otherwise return EPSG:4326"
        in instructions
    )
    assert definition["files"][0]["source_row_count"] == 1001
    assert definition["files"][0]["columns"][-1]["value_type"] == "string"
    assert definition["files"][0]["columns"][-1]["rule"]["kind"] == "choices"
    assert definition["files"][0]["columns"][-1]["nullable"] is nullable
    assert metadata == {
        "model": "gpt-6.1-sol",
        "response_id": "resp-test",
    }
    factory.assert_called_once_with(api_key="test-key", timeout=60, max_retries=2)


@pytest.mark.parametrize("status", ["incomplete", "completed"])
def test_analysis_rejects_incomplete_or_refused_output(status, samples, settings):
    settings.OPENAI_API_KEY = "test-key"
    with patch("pipesets.template_analysis.OpenAI") as factory:
        factory.return_value.__enter__.return_value.responses.parse.return_value = (
            SimpleNamespace(status=status, output_parsed=None)
        )
        with pytest.raises(AnalysisError):
            infer_template(samples)


def test_analysis_requires_worker_credentials(samples, settings):
    settings.OPENAI_API_KEY = ""
    with pytest.raises(AnalysisError, match="OPENAI_API_KEY"):
        infer_template(samples)


@pytest.mark.parametrize(
    "change", ["filename", "column", "fk", "cycle", "type", "range", "timestamp"]
)
def test_inconsistent_template_settings_are_rejected(change, samples, result):
    changed = deepcopy(result)
    first, second = changed["files"]
    if change == "filename":
        first["filename"] = "other.csv"
    elif change == "column":
        first["columns"].reverse()
    elif change == "fk":
        second["columns"][0]["rule"]["column"] = "missing"
    elif change == "cycle":
        second["primary_key"] = "asset_id"
        first["columns"][0]["rule"] = {
            "kind": "foreign_key",
            "filename": "equipment.parquet",
            "column": "asset_id",
        }
    elif change == "type":
        first["columns"][1]["value_type"] = "integer"
    elif change == "range":
        first["columns"][1] = column(
            "note", "integer", {"kind": "integer_range", "min": "2", "max": "1"}
        )
    else:
        first["columns"][2]["rule"]["max"] = "2025-12-31T00:00:00+09:00"

    with pytest.raises(ValueError):
        validate_inference(Inference.model_validate(changed), samples)


@pytest.mark.parametrize(
    "setting,value",
    [("value_type", "unknown"), ("rule", None)],
)
def test_unresolved_column_settings_are_rejected_with_their_location(
    samples, result, setting, value
):
    result["files"][1]["columns"][0][setting] = value

    with pytest.raises(ContractError) as error:
        validate_inference(Inference.model_validate(result), samples)

    assert "equipment.parquet: asset_id" in str(error.value)
    assert setting in str(error.value)


@pytest.mark.parametrize(
    "setting,value",
    [("type", None), ("encoding", None), ("crs", ""), ("crs", "  ")],
)
def test_unresolved_geometry_settings_are_rejected_with_their_location(
    samples, result, setting, value
):
    target = result["files"][0]["columns"][-2]
    target["value_type"] = "geometry"
    target["rule"] = {
        "kind": "geometry",
        "type": "Point",
        "encoding": "wkt",
        "crs": "EPSG:4326",
    }
    target["rule"][setting] = value

    with pytest.raises(ContractError) as error:
        validate_inference(Inference.model_validate(result), samples)

    assert "assets.csv: shape" in str(error.value)
    assert f"rule.{setting}" in str(error.value)


@pytest.mark.parametrize("value_type", ["string", "geometry"])
def test_geometry_types_and_rules_must_match(samples, result, value_type):
    target = result["files"][0]["columns"][-2]
    target["value_type"] = value_type
    if value_type == "string":
        target["rule"] = {
            "kind": "geometry",
            "type": "Point",
            "encoding": "wkt",
            "crs": "EPSG:4326",
        }
    else:
        target["rule"] = {"kind": "choices", "values": ["a", "b"]}

    with pytest.raises(ContractError):
        validate_inference(Inference.model_validate(result), samples)


@pytest.mark.parametrize("nullable", [False, True])
def test_resolved_nullability_is_accepted(samples, result, nullable):
    result["files"][0]["columns"][-1]["nullable"] = nullable

    validate_inference(Inference.model_validate(result), samples)


@pytest.mark.django_db
@pytest.mark.parametrize("has_saved_definition", [False, True])
def test_unresolved_analysis_fails_without_replacing_saved_results(
    samples, result, settings, has_saved_definition
):
    settings.OPENAI_API_KEY = "test-key"
    definition = deepcopy(result) if has_saved_definition else None
    metadata = {"model": "previous-model"} if has_saved_definition else {}
    template = Template.objects.create(
        name="Samples",
        file_count=2,
        status="queued",
        definition=definition,
        analysis_metadata=metadata,
    )
    result["files"][1]["columns"][0]["rule"] = None
    samples[1]["rows"] = [["sensitive-cell-value"]]
    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(result),
        model="test-model",
        id="resp-test",
    )
    with (
        patch("pipesets.tasks.template.load_samples", return_value=samples),
        patch("pipesets.template_analysis.OpenAI") as factory,
    ):
        factory.return_value.__enter__.return_value.responses.parse.return_value = (
            response
        )
        analyze_template(str(template.id))

    template.refresh_from_db()
    assert template.status == "failed"
    assert "equipment.parquet: asset_id" in template.failure_reason
    assert "rule" in template.failure_reason
    assert "sensitive-cell-value" not in template.failure_reason
    assert template.definition == definition
    assert template.analysis_metadata == metadata


def test_unexpected_output_fields_are_rejected(result):
    result["extra"] = "unexpected"
    with pytest.raises(ValidationError):
        Inference.model_validate(result)


@pytest.mark.parametrize("setting", ["nullable", "crs"])
def test_analysis_response_requires_nullability_and_geometry_crs(result, setting):
    target = result["files"][0]["columns"][-1]
    if setting == "nullable":
        target["nullable"] = None
    else:
        target["value_type"] = "geometry"
        target["rule"] = {
            "kind": "geometry",
            "type": "Point",
            "encoding": "wkt",
            "crs": None,
        }

    with pytest.raises(ValidationError) as error:
        Inference.model_validate(result)

    assert any(detail["loc"][-1] == setting for detail in error.value.errors())


@pytest.fixture
def storage():
    with patch("pipesets.utils.template.storage_client") as factory:
        yield factory.return_value


def stored_file(storage, template, filename, data, size=None):
    storage.get_paginator.return_value.paginate.return_value = [
        {
            "Contents": [
                {
                    "Key": f"{template.id}/{filename}",
                    "Size": len(data) if size is None else size,
                }
            ]
        }
    ]
    body = io.BytesIO(data)
    storage.get_object.return_value = {"Body": body}
    return body


@pytest.mark.parametrize("data", [b"", b"a,a\n1,2\n", b"a,\n1,2\n"])
def test_files_without_unique_nonempty_columns_are_rejected(storage, data):
    template = SimpleNamespace(id="test", file_count=1)
    body = stored_file(storage, template, "sample.csv", data)
    with pytest.raises(ValueError):
        load_samples(template)

    assert body.closed


@pytest.mark.parametrize("limit", ["file", "total", "input", "download", "count"])
def test_sample_resource_limits_are_enforced(storage, monkeypatch, limit):
    template = SimpleNamespace(id="test", file_count=1)
    stored_file(storage, template, "sample.csv", b"id\n0001\n")
    if limit == "count":
        template.file_count = 2
    elif limit == "download":
        stored_file(storage, template, "sample.csv", b"id\n0001\n", size=1)
        monkeypatch.setattr("pipesets.utils.template.MAX_FILE_BYTES", 4)
    else:
        key = {
            "file": "MAX_FILE_BYTES",
            "total": "MAX_TOTAL_BYTES",
            "input": "MAX_INPUT_BYTES",
        }[limit]
        monkeypatch.setattr(f"pipesets.utils.template.{key}", 4)

    with pytest.raises(ValueError):
        load_samples(template)

    storage.delete_object.assert_not_called()


@pytest.mark.django_db
def test_analysis_job_saves_results_once_and_preserves_uploads(
    storage, result, settings
):
    settings.OPENAI_API_KEY = "test-key"
    template = Template.objects.create(name="Samples", file_count=1, status="queued")
    result["files"] = result["files"][:1]
    columns = result["files"][0]["columns"]

    header = ",".join(c["name"] for c in columns)
    row = ",".join(["0001", "hello", "", "POINT (139 35)", ""])
    stored_file(storage, template, "assets.csv", f"{header}\n{row}\n".encode())
    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(result),
        model="gpt-6.1-sol",
        id="resp-test",
    )
    with patch("pipesets.template_analysis.OpenAI") as factory:
        client = factory.return_value.__enter__.return_value
        client.responses.parse.return_value = response
        analyze_template(str(template.id))
        analyze_template(str(template.id))

    template.refresh_from_db()
    assert template.status == "succeeded"
    assert template.definition["files"][0]["source_row_count"] == 1
    assert template.analysis_metadata["response_id"] == "resp-test"
    assert template.definition["files"][0]["columns"] == columns
    assert "geometry" not in template.definition["files"][0]
    client.responses.parse.assert_called_once()
    storage.delete_object.assert_not_called()


@pytest.mark.django_db
@pytest.mark.parametrize("primary_key", [None, "asset_id"])
@pytest.mark.parametrize("has_saved_definition", [False, True])
def test_files_without_geometry_or_foreign_keys_fail_analysis_without_replacing_saved_results(
    samples, result, settings, primary_key, has_saved_definition
):
    settings.OPENAI_API_KEY = "test-key"
    definition = deepcopy(result) if has_saved_definition else None
    metadata = {"model": "previous-model"} if has_saved_definition else {}
    template = Template.objects.create(
        name="Samples",
        file_count=2,
        status="queued",
        definition=definition,
        analysis_metadata=metadata,
    )
    result["files"][1]["primary_key"] = primary_key
    result["files"][1]["columns"][0]["rule"] = {"kind": "sequence"}
    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(result),
        model="test-model",
        id="resp-test",
    )
    with (
        patch("pipesets.tasks.template.load_samples", return_value=samples),
        patch("pipesets.template_analysis.OpenAI") as factory,
    ):
        factory.return_value.__enter__.return_value.responses.parse.return_value = (
            response
        )
        analyze_template(str(template.id))

    template.refresh_from_db()
    assert template.status == "failed"
    assert template.failure_reason == (
        "A geometry column or foreign key column is required for equipment.parquet."
    )
    assert template.definition == definition
    assert template.analysis_metadata == metadata


@pytest.mark.parametrize("has_geometry", [False, True])
def test_foreign_key_columns_in_separate_files_are_accepted(
    samples, result, has_geometry
):
    if has_geometry:
        result["files"][1]["columns"].append(
            deepcopy(result["files"][0]["columns"][-2])
        )
        samples[1]["column_names"].append("shape")

    result["files"][1]["primary_key"] = "asset_id"
    result["files"].append(
        {
            "filename": "details.csv",
            "primary_key": None,
            "columns": [
                column(
                    "equipment_id",
                    rule={
                        "kind": "foreign_key",
                        "filename": "equipment.parquet",
                        "column": "asset_id",
                    },
                )
            ],
        }
    )
    samples.append({"filename": "details.csv", "column_names": ["equipment_id"]})

    validate_inference(Inference.model_validate(result), samples)


@pytest.mark.django_db
@pytest.mark.parametrize("foreign_key_count", [2, 3])
@pytest.mark.parametrize("has_saved_definition", [False, True])
def test_multiple_foreign_key_columns_fail_analysis_without_replacing_saved_results(
    samples, result, settings, foreign_key_count, has_saved_definition
):
    settings.OPENAI_API_KEY = "test-key"
    definition = deepcopy(result) if has_saved_definition else None
    metadata = {"model": "previous-model"} if has_saved_definition else {}
    template = Template.objects.create(
        name="Samples",
        file_count=2,
        status="queued",
        definition=definition,
        analysis_metadata=metadata,
    )
    columns = result["files"][1]["columns"]
    for index in range(1, foreign_key_count):
        columns.append(column(f"asset_id_{index}", rule=deepcopy(columns[0]["rule"])))

    samples[1]["column_names"] = [c["name"] for c in columns]
    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(result),
        model="test-model",
        id="resp-test",
    )
    with (
        patch("pipesets.tasks.template.load_samples", return_value=samples),
        patch("pipesets.template_analysis.OpenAI") as factory,
    ):
        factory.return_value.__enter__.return_value.responses.parse.return_value = (
            response
        )
        analyze_template(str(template.id))

    template.refresh_from_db()
    assert template.status == "failed"
    assert template.failure_reason == (
        "Multiple foreign key columns are unsupported for equipment.parquet: "
        f"{', '.join(c['name'] for c in columns)}."
    )
    assert template.definition == definition
    assert template.analysis_metadata == metadata


def test_geometry_columns_in_separate_files_are_accepted(samples, result):
    for file in result["files"]:
        target = next(
            (c for c in file["columns"] if c["value_type"] == "geometry"),
            file["columns"][-1],
        )
        target["value_type"] = "geometry"
        target["rule"] = {
            "kind": "geometry",
            "type": "Point",
            "encoding": "wkt",
            "crs": "EPSG:4326",
        }

    validate_inference(Inference.model_validate(result), samples)


@pytest.mark.django_db
@pytest.mark.parametrize("geometry_count", [2, 3])
@pytest.mark.parametrize("has_saved_definition", [False, True])
def test_multiple_geometry_columns_fail_analysis_without_replacing_saved_results(
    storage, result, settings, geometry_count, has_saved_definition
):
    settings.OPENAI_API_KEY = "test-key"
    definition = deepcopy(result) if has_saved_definition else None
    metadata = {"model": "previous-model"} if has_saved_definition else {}
    template = Template.objects.create(
        name="Samples",
        file_count=1,
        status="queued",
        definition=definition,
        analysis_metadata=metadata,
    )
    result["files"] = result["files"][:1]
    columns = result["files"][0]["columns"]
    columns.remove(next(c for c in columns if c["value_type"] == "geometry"))
    geometry_names = [f"shape_{index}" for index in range(geometry_count)]
    for name in geometry_names:
        columns.append(
            column(
                name,
                "geometry",
                {
                    "kind": "geometry",
                    "type": "Point",
                    "encoding": "wkt",
                    "crs": "EPSG:4326",
                },
            )
        )

    header = ",".join(c["name"] for c in columns)
    stored_file(storage, template, "assets.csv", f"{header}\n".encode())
    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(result),
        model="test-model",
        id="resp-test",
    )
    with patch("pipesets.template_analysis.OpenAI") as factory:
        factory.return_value.__enter__.return_value.responses.parse.return_value = (
            response
        )
        analyze_template(str(template.id))

    template.refresh_from_db()
    assert template.status == "failed"
    assert "Multiple geometry columns" in template.failure_reason
    assert "assets.csv" in template.failure_reason
    for name in geometry_names:
        assert name in template.failure_reason

    assert template.definition == definition
    assert template.analysis_metadata == metadata
    storage.delete_object.assert_not_called()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "error",
    [
        AnalysisError("OPENAI_API_KEY is not configured for the worker."),
        APITimeoutError(request=httpx.Request("POST", "https://api.openai.com")),
        APIConnectionError(request=httpx.Request("POST", "https://api.openai.com")),
        RateLimitError(
            "sensitive body",
            response=httpx.Response(
                429, request=httpx.Request("POST", "https://api.openai.com")
            ),
            body=None,
        ),
        ValueError("sensitive sample"),
    ],
)
def test_failed_analysis_records_safe_failure_without_a_definition(error):
    template = Template.objects.create(name="Samples", file_count=1, status="queued")
    with (
        patch("pipesets.tasks.template.load_samples", return_value=[]),
        patch("pipesets.tasks.template.infer_template", side_effect=error),
    ):
        analyze_template(str(template.id))

    template.refresh_from_db()
    assert template.status == "failed"
    assert template.failure_reason
    assert "sensitive" not in template.failure_reason
    assert template.definition is None


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["uploading", "analyzing", "succeeded", "failed"])
def test_analysis_ignores_jobs_that_are_not_queued(status):
    template = Template.objects.create(name="Samples", file_count=1, status=status)
    with patch("pipesets.tasks.template.load_samples") as load:
        analyze_template(str(template.id))

    load.assert_not_called()


@pytest.mark.parametrize(
    "value_type,rule",
    [
        ("integer", {"kind": "integer_range", "min": "-5", "max": "10"}),
        (
            "decimal",
            {"kind": "decimal_range", "min": "-1.00", "max": "2.50", "scale": 2},
        ),
        ("date", {"kind": "date_range", "min": "2024-02-29", "max": "2026-01-01"}),
        (
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "2026-01-01T00:00:00",
                "max": "2026-01-02T00:00:00",
                "timezone": None,
            },
        ),
        (
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "2026-01-01T00:00:00Z",
                "max": "2026-01-02T00:00:00Z",
                "timezone": "UTC",
            },
        ),
        ("string", {"kind": "choices", "values": ["001", "002"]}),
        ("boolean", {"kind": "boolean"}),
        ("string", {"kind": "uuid"}),
        ("string", {"kind": "sequence"}),
        ("integer", {"kind": "sequence"}),
    ],
)
def test_supported_generation_rules_are_accepted(value_type, rule, samples, result):
    result["files"][0]["columns"][1] = column("note", value_type, rule)
    inference = Inference.model_validate(result)

    validate_inference(inference, samples)


@pytest.mark.parametrize(
    "value_type,rule",
    [
        ("integer", {"kind": "integer_range", "min": "1", "max": "1"}),
        (
            "decimal",
            {"kind": "decimal_range", "min": "1.00", "max": "1.00", "scale": 2},
        ),
        ("date", {"kind": "date_range", "min": "2026-01-01", "max": "2026-01-01"}),
        (
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "2026-01-01T00:00:00",
                "max": "2026-01-01T00:00:00",
                "timezone": None,
            },
        ),
    ],
)
def test_equal_range_bounds_are_accepted(value_type, rule, samples, result):
    result["files"][0]["columns"][1] = column("note", value_type, rule)
    inference = Inference.model_validate(result)

    validate_inference(inference, samples)


@pytest.mark.parametrize(
    "value_type,rule",
    [
        ("integer", {"kind": "integer_range", "min": "1.5", "max": "2"}),
        ("decimal", {"kind": "decimal_range", "min": "NaN", "max": "2", "scale": 0}),
        (
            "decimal",
            {"kind": "decimal_range", "min": "1.001", "max": "2.00", "scale": 2},
        ),
        ("date", {"kind": "date_range", "min": "2026-02-30", "max": "2026-03-01"}),
        ("string", {"kind": "choices", "values": []}),
        (
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "not-a-timestamp",
                "max": "2026-01-02T00:00:00.002",
                "timezone": None,
            },
        ),
        (
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "2026-01-01T00:00:00+09:00",
                "max": "2026-01-02T00:00:00+09:00",
                "timezone": "UTC",
            },
        ),
    ],
)
def test_invalid_generation_settings_are_rejected(value_type, rule, samples, result):
    result["files"][0]["columns"][1] = column("note", value_type, rule)
    inference = Inference.model_validate(result)

    with pytest.raises((ValueError, ArithmeticError)):
        validate_inference(inference, samples)


@pytest.mark.parametrize("first_status", [200, 429])
def test_sdk_requests_strict_json_and_retries_rate_limits(
    first_status, samples, result, settings
):
    from openai import OpenAI

    settings.OPENAI_API_KEY = "test-key"
    requests = []

    def respond(request):
        import json

        requests.append(json.loads(request.content))
        if len(requests) == 1 and first_status == 429:
            return httpx.Response(
                429,
                headers={"retry-after-ms": "1"},
                json={"error": {"message": "Rate limit", "type": "rate_limit_error"}},
            )

        return httpx.Response(
            200,
            json={
                "id": "resp-http",
                "object": "response",
                "created_at": 0,
                "status": "completed",
                "model": "gpt-6.1-sol",
                "output": [
                    {
                        "id": "msg-http",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps(result),
                                "annotations": [],
                            }
                        ],
                    }
                ],
            },
        )

    client = OpenAI(
        api_key="test-key",
        max_retries=2,
        http_client=httpx.Client(transport=httpx.MockTransport(respond)),
    )
    with patch("pipesets.template_analysis.OpenAI", return_value=client):
        definition, _ = infer_template(samples)

    assert len(requests) == (2 if first_status == 429 else 1)
    assert requests[-1]["text"]["format"]["type"] == "json_schema"
    assert requests[-1]["text"]["format"]["strict"] is True
    assert requests[-1]["instructions"] == PROMPT
    definitions = requests[-1]["text"]["format"]["schema"]["$defs"]
    assert definitions["Column"]["properties"]["nullable"]["type"] == "boolean"
    assert definitions["GeometryRule"]["properties"]["crs"]["type"] == "string"

    assert requests[-1]["store"] is False
    assert definition["files"][0]["columns"][-1]["value_type"] == "string"
