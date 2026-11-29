from copy import deepcopy

import pytest
from pydantic import ValidationError

from pipesets.models.template_contract import (
    ContractError,
    Inference,
    validate_inference,
)
from pipesets.tests.template_helpers import column


@pytest.mark.parametrize(
    "change", ["filename", "column", "fk", "cycle", "type", "range", "timestamp"]
)
def test_inconsistent_template_settings_are_rejected(
    change, template_samples, inference_result
):
    changed = deepcopy(inference_result)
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
        validate_inference(Inference.model_validate(changed), template_samples)


@pytest.mark.parametrize(
    "setting,value",
    [("value_type", "unknown"), ("rule", None)],
)
def test_unresolved_column_settings_are_rejected_with_their_location(
    template_samples, inference_result, setting, value
):
    inference_result["files"][1]["columns"][0][setting] = value

    with pytest.raises(ContractError) as error:
        validate_inference(Inference.model_validate(inference_result), template_samples)

    assert "equipment.parquet: asset_id" in str(error.value)
    assert setting in str(error.value)


@pytest.mark.parametrize(
    "setting,value",
    [("type", None), ("encoding", None), ("crs", ""), ("crs", "  ")],
)
def test_unresolved_geometry_settings_are_rejected_with_their_location(
    template_samples, inference_result, setting, value
):
    target = inference_result["files"][0]["columns"][-2]
    target["value_type"] = "geometry"
    target["rule"] = {
        "kind": "geometry",
        "type": "Point",
        "encoding": "wkt",
        "crs": "EPSG:4326",
    }
    target["rule"][setting] = value

    with pytest.raises(ContractError) as error:
        validate_inference(Inference.model_validate(inference_result), template_samples)

    assert "assets.csv: shape" in str(error.value)
    assert f"rule.{setting}" in str(error.value)


@pytest.mark.parametrize("value_type", ["string", "geometry"])
def test_geometry_types_and_rules_must_match(
    template_samples, inference_result, value_type
):
    target = inference_result["files"][0]["columns"][-2]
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
        validate_inference(Inference.model_validate(inference_result), template_samples)


@pytest.mark.parametrize("nullable", [False, True])
def test_resolved_nullability_is_accepted(template_samples, inference_result, nullable):
    inference_result["files"][0]["columns"][-1]["nullable"] = nullable

    validate_inference(Inference.model_validate(inference_result), template_samples)


def test_unexpected_output_fields_are_rejected(inference_result):
    inference_result["extra"] = "unexpected"
    with pytest.raises(ValidationError):
        Inference.model_validate(inference_result)


@pytest.mark.parametrize("setting", ["nullable", "crs"])
def test_analysis_response_requires_nullability_and_geometry_crs(
    inference_result, setting
):
    target = inference_result["files"][0]["columns"][-1]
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
        Inference.model_validate(inference_result)

    assert any(detail["loc"][-1] == setting for detail in error.value.errors())


@pytest.mark.parametrize("has_geometry", [False, True])
def test_foreign_key_columns_in_separate_files_are_accepted(
    template_samples, inference_result, has_geometry
):
    if has_geometry:
        inference_result["files"][1]["columns"].append(
            deepcopy(inference_result["files"][0]["columns"][-2])
        )
        template_samples[1]["column_names"].append("shape")

    inference_result["files"][1]["primary_key"] = "asset_id"
    inference_result["files"].append(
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
    template_samples.append(
        {"filename": "details.csv", "column_names": ["equipment_id"]}
    )

    validate_inference(Inference.model_validate(inference_result), template_samples)


def test_geometry_columns_in_separate_files_are_accepted(
    template_samples, inference_result
):
    for file in inference_result["files"]:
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

    validate_inference(Inference.model_validate(inference_result), template_samples)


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
def test_supported_generation_rules_are_accepted(
    value_type, rule, template_samples, inference_result
):
    inference_result["files"][0]["columns"][1] = column("note", value_type, rule)
    inference = Inference.model_validate(inference_result)

    validate_inference(inference, template_samples)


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
def test_equal_range_bounds_are_accepted(
    value_type, rule, template_samples, inference_result
):
    inference_result["files"][0]["columns"][1] = column("note", value_type, rule)
    inference = Inference.model_validate(inference_result)

    validate_inference(inference, template_samples)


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
def test_invalid_generation_settings_are_rejected(
    value_type, rule, template_samples, inference_result
):
    inference_result["files"][0]["columns"][1] = column("note", value_type, rule)
    inference = Inference.model_validate(inference_result)

    with pytest.raises((ValueError, ArithmeticError)):
        validate_inference(inference, template_samples)
