from copy import deepcopy

import pytest
from pydantic import ValidationError

from pipesets.models.template_contract import (
    ContractError,
    Inference,
    validate_inference,
)
from pipesets.tests.template_helpers import column


@pytest.fixture
def multiple_reference_samples(template_samples, inference_result):
    columns = inference_result["files"][1]["columns"]
    for name in ("asset_copy_id", "other_asset_id"):
        columns.append(column(name, rule=deepcopy(columns[0]["rule"])))

    template_samples[1]["column_names"] = [c["name"] for c in columns]
    return template_samples, inference_result


@pytest.mark.parametrize(
    "rows,offsets",
    [
        pytest.param(
            [["a", "a", "a"], ["b", "b", "b"]], [0, 0, 0], id="all-records-match"
        ),
        pytest.param(
            [["a", "b", "c"]], [0, 1, 2], id="every-column-has-a-distinct-group"
        ),
        pytest.param(
            [["a", "a", "b"], ["b", "b", "c"]],
            [0, 0, 1],
            id="matching-and-distinct-groups-coexist",
        ),
        pytest.param(
            [["a", "a", "a"], ["b", "c", "b"]],
            [0, 1, 0],
            id="one-exception-separates-record-groups",
        ),
    ],
)
def test_foreign_keys_share_offsets_only_when_all_sampled_records_match(
    multiple_reference_samples, rows, offsets
):
    # Provide foreign keys with the selected sampled record relationships.
    samples, result = multiple_reference_samples
    samples[1]["rows"] = rows
    for target_column, offset in zip(
        result["files"][1]["columns"], offsets, strict=True
    ):
        target_column["rule"]["row_offset"] = offset

    # Validate the inferred relationships and verify that their offsets are accepted.
    validate_inference(Inference.model_validate(result), samples)


@pytest.mark.parametrize(
    "row,offsets",
    [
        pytest.param([None, "", None], [0, 0, 0], id="null-and-empty-are-equivalent"),
        pytest.param(
            ["a", None, "a"], [0, 1, 0], id="one-missing-value-separates-groups"
        ),
    ],
)
def test_missing_foreign_key_values_participate_in_record_comparisons(
    multiple_reference_samples, row, offsets
):
    # Include the selected missing values in the sampled foreign keys.
    samples, result = multiple_reference_samples
    samples[1]["rows"] = [row]
    for target_column, offset in zip(
        result["files"][1]["columns"], offsets, strict=True
    ):
        target_column["rule"]["row_offset"] = offset

    # Validate the inferred relationships and verify that missing values are compared.
    validate_inference(Inference.model_validate(result), samples)


def test_foreign_keys_without_sampled_rows_share_the_same_record_group(
    multiple_reference_samples,
):
    # Provide no sampled rows and leave all foreign keys at the default offset.
    samples, result = multiple_reference_samples
    samples[1]["rows"] = []

    # Validate the inferred relationships and verify that the single group is accepted.
    validate_inference(Inference.model_validate(result), samples)


@pytest.mark.parametrize(
    "offsets",
    [
        pytest.param([1, 1, 1], id="offsets-must-start-at-zero"),
        pytest.param([0, 2, 0], id="offsets-must-not-skip-a-group"),
        pytest.param([0, 1, 0], id="matching-values-must-share-an-offset"),
        pytest.param([0, 0, 0], id="different-values-must-have-distinct-offsets"),
    ],
)
def test_inconsistent_foreign_key_offsets_are_rejected(
    multiple_reference_samples, offsets
):
    # Provide offsets that conflict with column order or sampled record groups.
    samples, result = multiple_reference_samples
    samples[1]["rows"] = [["a", "a", "b"]]
    for target_column, offset in zip(
        result["files"][1]["columns"], offsets, strict=True
    ):
        target_column["rule"]["row_offset"] = offset

    # Verify: Validation rejects the offsets and identifies the affected file and setting.
    with pytest.raises(ContractError, match="row_offset.*equipment.parquet"):
        validate_inference(Inference.model_validate(result), samples)


@pytest.mark.parametrize(
    "offset",
    [
        pytest.param(-1, id="negative-offset-is-rejected"),
        pytest.param(0.5, id="fractional-offset-is-rejected"),
        pytest.param(True, id="boolean-offset-is-rejected"),
        pytest.param(None, id="null-offset-is-rejected"),
    ],
)
def test_foreign_key_offsets_require_nonnegative_integers(inference_result, offset):
    # Set a foreign key offset to an unsupported value.
    inference_result["files"][1]["columns"][0]["rule"]["row_offset"] = offset

    # Verify: Response validation rejects the unsupported offset.
    with pytest.raises(ValidationError):
        Inference.model_validate(inference_result)


@pytest.mark.parametrize(
    "change",
    [
        pytest.param("filename", id="filename-must-match-source"),
        pytest.param("column", id="column-order-must-match-source"),
        pytest.param("fk", id="foreign-key-target-must-exist"),
        pytest.param("cycle", id="dependency-cycle-is-rejected"),
        pytest.param("type", id="rule-must-match-value-type"),
        pytest.param("range", id="reversed-integer-range-is-rejected"),
        pytest.param("timestamp", id="reversed-timestamp-range-is-rejected"),
    ],
)
def test_inconsistent_template_settings_are_rejected(
    change, template_samples, inference_result
):
    # Change one inferred setting so it conflicts with the source or generation constraints.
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

    # Verify: Validation raises ValueError for inconsistent inferred settings.
    with pytest.raises(ValueError):
        validate_inference(Inference.model_validate(changed), template_samples)


@pytest.mark.parametrize(
    "setting,value",
    [
        pytest.param("value_type", "unknown", id="unknown-type-reports-column"),
        pytest.param("rule", None, id="missing-rule-reports-column"),
    ],
)
def test_unresolved_column_settings_are_rejected_with_their_location(
    template_samples, inference_result, setting, value
):
    # Leave the selected column setting unresolved.
    inference_result["files"][1]["columns"][0][setting] = value

    # Verify: Validation rejects the unresolved setting and identifies its file, column, and setting.
    with pytest.raises(ContractError) as error:
        validate_inference(Inference.model_validate(inference_result), template_samples)

    # Verify that the error identifies the affected file, column, or setting.
    assert "equipment.parquet: asset_id" in str(error.value)
    assert setting in str(error.value)


@pytest.mark.parametrize(
    "setting,value",
    [
        pytest.param("type", None, id="missing-geometry-type-reports-column"),
        pytest.param("encoding", None, id="missing-encoding-reports-column"),
        pytest.param("crs", "", id="empty-crs-reports-column"),
        pytest.param("crs", "  ", id="whitespace-crs-reports-column"),
    ],
)
def test_unresolved_geometry_settings_are_rejected_with_their_location(
    template_samples, inference_result, setting, value
):
    # Leave the selected geometry setting unresolved.
    target = inference_result["files"][0]["columns"][-2]
    target["value_type"] = "geometry"
    target["rule"] = {
        "kind": "geometry",
        "type": "Point",
        "encoding": "wkt",
        "crs": "EPSG:4326",
    }
    target["rule"][setting] = value

    # Verify: Validation rejects the unresolved geometry setting and identifies its location.
    with pytest.raises(ContractError) as error:
        validate_inference(Inference.model_validate(inference_result), template_samples)

    # Verify that the error identifies the affected file, column, or setting.
    assert "assets.csv: shape" in str(error.value)
    assert f"rule.{setting}" in str(error.value)


@pytest.mark.parametrize(
    "value_type",
    [
        pytest.param("string", id="scalar-type-rejects-geometry-rule"),
        pytest.param("geometry", id="geometry-type-rejects-scalar-rule"),
    ],
)
def test_geometry_types_and_rules_must_match(
    template_samples, inference_result, value_type
):
    # Pair the selected column type with a rule for the other type.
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

    # Verify: Validation rejects the mismatch between the column type and its generation rule.
    with pytest.raises(ContractError):
        validate_inference(Inference.model_validate(inference_result), template_samples)


def test_unexpected_output_fields_are_rejected(inference_result):
    # Add an undeclared field to the analysis response.
    inference_result["extra"] = "unexpected"

    # Verify: Response validation rejects undeclared output fields.
    with pytest.raises(ValidationError):
        Inference.model_validate(inference_result)


@pytest.mark.parametrize(
    "setting",
    [
        pytest.param("nullable", id="null-nullability-is-rejected"),
        pytest.param("crs", id="null-crs-is-rejected"),
    ],
)
def test_analysis_response_requires_nullability_and_geometry_crs(
    inference_result, setting
):
    # Set the selected required analysis setting to null.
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

    # Verify: Response validation rejects the null setting and identifies the affected field.
    with pytest.raises(ValidationError) as error:
        Inference.model_validate(inference_result)

    # Verify that the error identifies the affected file, column, or setting.
    assert any(detail["loc"][-1] == setting for detail in error.value.errors())


@pytest.mark.parametrize(
    "has_geometry",
    [
        pytest.param(False, id="foreign-key-chain-without-geometry-is-accepted"),
        pytest.param(True, id="foreign-key-chain-with-geometry-is-accepted"),
    ],
)
def test_foreign_key_columns_in_separate_files_are_accepted(
    template_samples, inference_result, has_geometry
):
    # Create a foreign key chain across files with the selected geometry presence.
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

    # Validate the settings and verify that they are accepted without an exception.
    validate_inference(Inference.model_validate(inference_result), template_samples)


def test_geometry_columns_in_separate_files_are_accepted(
    template_samples, inference_result
):
    # Give each source file its own geometry column.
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

    # Validate the settings and verify that they are accepted without an exception.
    validate_inference(Inference.model_validate(inference_result), template_samples)


@pytest.mark.parametrize(
    "value_type,rule",
    [
        pytest.param(
            "integer",
            {"kind": "integer_range", "min": "-5", "max": "10"},
            id="integer-range-is-supported",
        ),
        pytest.param(
            "decimal",
            {"kind": "decimal_range", "min": "-1.00", "max": "2.50", "scale": 2},
            id="decimal-range-is-supported",
        ),
        pytest.param(
            "date",
            {"kind": "date_range", "min": "2024-02-29", "max": "2026-01-01"},
            id="leap-day-range-is-supported",
        ),
        pytest.param(
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "2026-01-01T00:00:00",
                "max": "2026-01-02T00:00:00",
                "timezone": None,
            },
            id="naive-timestamp-range-is-supported",
        ),
        pytest.param(
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "2026-01-01T00:00:00Z",
                "max": "2026-01-02T00:00:00Z",
                "timezone": "UTC",
            },
            id="utc-timestamp-range-is-supported",
        ),
        pytest.param(
            "string",
            {"kind": "choices", "values": ["001", "002"]},
            id="string-choices-are-supported",
        ),
        pytest.param("boolean", {"kind": "boolean"}, id="boolean-rule-is-supported"),
        pytest.param("string", {"kind": "uuid"}, id="uuid-rule-is-supported"),
        pytest.param("string", {"kind": "sequence"}, id="string-sequence-is-supported"),
        pytest.param(
            "integer", {"kind": "sequence"}, id="integer-sequence-is-supported"
        ),
    ],
)
def test_supported_generation_rules_are_accepted(
    value_type, rule, template_samples, inference_result
):
    # Apply the selected supported rule to a source column.
    inference_result["files"][0]["columns"][1] = column("note", value_type, rule)

    # Validate the analysis response structure.
    inference = Inference.model_validate(inference_result)

    # Validate the settings and verify that they are accepted without an exception.
    validate_inference(inference, template_samples)


@pytest.mark.parametrize(
    "value_type,rule",
    [
        pytest.param(
            "integer",
            {"kind": "integer_range", "min": "1", "max": "1"},
            id="equal-integer-bounds-are-accepted",
        ),
        pytest.param(
            "decimal",
            {"kind": "decimal_range", "min": "1.00", "max": "1.00", "scale": 2},
            id="equal-decimal-bounds-are-accepted",
        ),
        pytest.param(
            "date",
            {"kind": "date_range", "min": "2026-01-01", "max": "2026-01-01"},
            id="equal-date-bounds-are-accepted",
        ),
        pytest.param(
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "2026-01-01T00:00:00",
                "max": "2026-01-01T00:00:00",
                "timezone": None,
            },
            id="equal-timestamp-bounds-are-accepted",
        ),
    ],
)
def test_equal_range_bounds_are_accepted(
    value_type, rule, template_samples, inference_result
):
    # Apply a range whose minimum and maximum are equal.
    inference_result["files"][0]["columns"][1] = column("note", value_type, rule)

    # Validate the analysis response structure.
    inference = Inference.model_validate(inference_result)

    # Validate the settings and verify that they are accepted without an exception.
    validate_inference(inference, template_samples)


@pytest.mark.parametrize(
    "value_type,rule",
    [
        pytest.param(
            "integer",
            {"kind": "integer_range", "min": "1.5", "max": "2"},
            id="fractional-integer-bound-is-rejected",
        ),
        pytest.param(
            "decimal",
            {"kind": "decimal_range", "min": "NaN", "max": "2", "scale": 0},
            id="nonfinite-decimal-bound-is-rejected",
        ),
        pytest.param(
            "decimal",
            {"kind": "decimal_range", "min": "1.001", "max": "2.00", "scale": 2},
            id="excess-decimal-scale-is-rejected",
        ),
        pytest.param(
            "date",
            {"kind": "date_range", "min": "2026-02-30", "max": "2026-03-01"},
            id="impossible-date-is-rejected",
        ),
        pytest.param(
            "string", {"kind": "choices", "values": []}, id="empty-choices-are-rejected"
        ),
        pytest.param(
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "not-a-timestamp",
                "max": "2026-01-02T00:00:00.002",
                "timezone": None,
            },
            id="malformed-timestamp-is-rejected",
        ),
        pytest.param(
            "timestamp",
            {
                "kind": "timestamp_range",
                "min": "2026-01-01T00:00:00+09:00",
                "max": "2026-01-02T00:00:00+09:00",
                "timezone": "UTC",
            },
            id="mismatched-timezone-is-rejected",
        ),
    ],
)
def test_invalid_generation_settings_are_rejected(
    value_type, rule, template_samples, inference_result
):
    # Apply the selected invalid generation rule to a source column.
    inference_result["files"][0]["columns"][1] = column("note", value_type, rule)

    # Validate the analysis response structure.
    inference = Inference.model_validate(inference_result)

    # Verify: Validation rejects the invalid generation rule.
    with pytest.raises((ValueError, ArithmeticError)):
        validate_inference(inference, template_samples)


@pytest.mark.parametrize(
    "values",
    [pytest.param([None], id="single-null"), pytest.param([None, None], id="all-null")],
)
def test_null_columns_are_accepted(template_samples, inference_result, values):
    # Define a nullable null column without a generation rule.
    target = inference_result["files"][0]["columns"][1]
    target.update(value_type="null", nullable=True, rule=None)
    template_samples[0]["rows"] = [["1", value, "", "", ""] for value in values]

    # Validate the definition and verify that null-only data is accepted.
    validate_inference(Inference.model_validate(inference_result), template_samples)


@pytest.mark.parametrize(
    "nullable,rule,value",
    [
        pytest.param(False, None, None, id="required-null-is-invalid"),
        pytest.param(
            True,
            {"kind": "choices", "values": [""]},
            None,
            id="null-cannot-have-a-rule",
        ),
        pytest.param(True, None, "", id="empty-text-is-not-null"),
        pytest.param(True, None, "x", id="nonempty-text-is-not-null"),
    ],
)
def test_inconsistent_null_columns_are_rejected(
    template_samples, inference_result, nullable, rule, value
):
    # Define a null column with an inconsistent setting or sampled value.
    target = inference_result["files"][0]["columns"][1]
    target.update(value_type="null", nullable=nullable, rule=rule)
    template_samples[0]["rows"] = [["1", value, "", "", ""]]

    # Verify that the inconsistent definition is rejected.
    with pytest.raises(ValueError, match="Null columns"):
        validate_inference(Inference.model_validate(inference_result), template_samples)


@pytest.mark.parametrize(
    "values",
    [
        pytest.param([""], id="empty-text"),
        pytest.param([None, ""], id="null-and-empty-text"),
    ],
)
def test_empty_columns_are_accepted(template_samples, inference_result, values):
    # Define a nullable empty column without a generation rule.
    inference_result["files"][0]["columns"][1].update(
        value_type="empty", nullable=True, rule=None
    )
    template_samples[0]["rows"] = [["1", value, "", "", ""] for value in values]

    # Validate the definition and verify that empty text is accepted.
    validate_inference(Inference.model_validate(inference_result), template_samples)


@pytest.mark.parametrize(
    "nullable,rule,values",
    [
        pytest.param(False, None, [""], id="required-empty-is-invalid"),
        pytest.param(
            True,
            {"kind": "choices", "values": [""]},
            [""],
            id="empty-cannot-have-a-rule",
        ),
        pytest.param(True, None, [None], id="all-null-is-not-empty-text"),
        pytest.param(True, None, ["x"], id="nonempty-text"),
        pytest.param(True, None, [" "], id="whitespace-is-not-empty-text"),
    ],
)
def test_inconsistent_empty_columns_are_rejected(
    template_samples, inference_result, nullable, rule, values
):
    # Define an empty column with an inconsistent setting or sampled value.
    inference_result["files"][0]["columns"][1].update(
        value_type="empty", nullable=nullable, rule=rule
    )
    template_samples[0]["rows"] = [["1", value, "", "", ""] for value in values]

    # Verify that inconsistent empty columns are rejected.
    with pytest.raises(ValueError, match="Empty columns"):
        validate_inference(Inference.model_validate(inference_result), template_samples)
