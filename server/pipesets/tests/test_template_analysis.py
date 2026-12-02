import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from pipesets.models.template_contract import (
    Inference,
)
from pipesets.template_analysis import PROMPT, AnalysisError, infer_template


@pytest.mark.parametrize(
    "geometry_type",
    [
        pytest.param("Point", id="point-type-is-preserved"),
        pytest.param("MultiLineString", id="multiline-type-is-preserved"),
    ],
)
@pytest.mark.parametrize(
    "nullable",
    [
        pytest.param(False, id="required-column-is-preserved"),
        pytest.param(True, id="nullable-column-is-preserved"),
    ],
)
def test_analysis_combines_inferred_rules_with_trusted_source_metadata(
    template_samples, inference_result, settings, nullable, geometry_type
):
    # Provide an analysis response with the selected column nullability and trusted sample metadata.
    settings.OPENAI_API_KEY = "test-key"
    settings.OPENAI_MODEL = "gpt-6.1-sol"
    inference_result["files"][0]["columns"][-1]["nullable"] = nullable

    inference_result["files"][0]["columns"][3]["rule"]["type"] = geometry_type

    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(inference_result),
        model="gpt-6.1-sol",
        id="resp-test",
    )
    with patch("pipesets.template_analysis.OpenAI") as factory:
        client = factory.return_value.__enter__.return_value
        client.responses.parse.return_value = response

        # Analyze the supplied source samples.
        definition, metadata = infer_template(template_samples)

    args = client.responses.parse.call_args.kwargs

    # Verify: The definition retains source metadata and inferred nullability, and records the model response.
    assert args["store"] is False
    assert args["model"] == "gpt-6.1-sol"
    assert args["instructions"] == PROMPT
    assert args["text_format"] is Inference
    assert len(args["input"]) == 1
    assert args["input"][0]["role"] == "user"
    assert json.loads(args["input"][0]["content"]) == template_samples
    assert definition["files"][0]["columns"][3]["rule"]["type"] == geometry_type
    assert definition["files"][0]["source_row_count"] == 1001
    assert definition["files"][0]["columns"][-1]["value_type"] == "string"
    assert definition["files"][0]["columns"][-1]["rule"]["kind"] == "choices"
    assert definition["files"][0]["columns"][-1]["nullable"] is nullable
    assert metadata == {
        "model": "gpt-6.1-sol",
        "response_id": "resp-test",
    }
    factory.assert_called_once_with(api_key="test-key", timeout=180, max_retries=0)


def test_analysis_preserves_geo_metadata(template_samples, inference_result, settings):
    # Supply source bounds and a model response preserving geo declarations without those bounds.
    settings.OPENAI_API_KEY = "test-key"
    source_geo = {
        "version": "1.1.0",
        "primary_column": "shape",
        "columns": {
            "shape": {
                "encoding": "WKB",
                "geometry_types": ["Point"],
                "bbox": [0, 0, 1, 1],
            }
        },
    }
    sample = template_samples[0]
    sample.update(
        {
            "filename": "assets.parquet",
            "format": "parquet",
            "source_schema": {"fields": [], "geo": source_geo, "metadata": []},
        }
    )
    inferred = inference_result["files"][0]
    inferred["filename"] = sample["filename"]
    inferred["columns"][3]["rule"]["encoding"] = "wkb"
    preserved_geo = json.loads(json.dumps(source_geo))
    preserved_geo["columns"]["shape"].pop("bbox")
    inferred["metadata"] = {"geo": json.dumps(preserved_geo)}
    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate({"files": [inferred]}),
        model="test-model",
        id="test-response",
    )

    # Analyze the sample using the model's metadata response.
    with patch("pipesets.template_analysis.OpenAI") as factory:
        factory.return_value.__enter__.return_value.responses.parse.return_value = (
            response
        )
        definition, _ = infer_template([sample])

    # Verify: The saved metadata comes from the model; raw source metadata is only analysis input.
    assert definition["files"][0]["metadata"] == inferred["metadata"]
    assert definition["files"][0]["source_schema"] == {"fields": []}
    args = factory.return_value.__enter__.return_value.responses.parse.call_args.kwargs
    assert (
        json.loads(args["input"][0]["content"])[0]["source_schema"]["geo"] == source_geo
    )


@pytest.mark.parametrize(
    "status",
    [
        pytest.param("incomplete", id="incomplete-response-is-rejected"),
        pytest.param("completed", id="refused-response-is-rejected"),
    ],
)
def test_analysis_rejects_incomplete_or_refused_output(
    status, template_samples, settings
):
    # Configure the worker credentials and an API response without parsed output.
    settings.OPENAI_API_KEY = "test-key"
    with patch("pipesets.template_analysis.OpenAI") as factory:
        factory.return_value.__enter__.return_value.responses.parse.return_value = (
            SimpleNamespace(status=status, output_parsed=None)
        )

        # Verify: Analysis raises AnalysisError instead of accepting a response without parsed output.
        with pytest.raises(AnalysisError):
            infer_template(template_samples)


def test_analysis_requires_worker_credentials(template_samples, settings):
    # Remove the worker API credentials.
    settings.OPENAI_API_KEY = ""

    # Verify: Analysis raises AnalysisError identifying the missing worker credentials.
    with pytest.raises(AnalysisError, match="OPENAI_API_KEY"):
        infer_template(template_samples)


@pytest.mark.parametrize(
    "values,expected_type",
    [
        pytest.param([None, None], "null", id="all-null"),
        pytest.param(["", ""], "empty", id="all-empty-text"),
        pytest.param([None, ""], "empty", id="null-and-empty-text"),
        pytest.param([None, " "], "string", id="whitespace-is-a-value"),
    ],
)
def test_analysis_preserves_the_distinction_between_null_and_empty_text(
    template_samples, inference_result, settings, values, expected_type
):
    # Supply sampled values and an inferred empty-string choice rule.
    settings.OPENAI_API_KEY = "test-key"
    target = inference_result["files"][0]["columns"][1]
    target.update(nullable=True, rule={"kind": "choices", "values": [""]})
    template_samples[0]["rows"] = [
        ["1", value, "2026-01-01", "POINT (139 35)", "a"] for value in values
    ]
    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(inference_result),
        model="test-model",
        id="test-response",
    )
    with patch("pipesets.template_analysis.OpenAI") as factory:
        factory.return_value.__enter__.return_value.responses.parse.return_value = (
            response
        )

        # Analyze the samples without relying on the model to identify constant empty values.
        definition, _ = infer_template(template_samples)

    # Verify that null, empty text, and whitespace retain distinct types.
    column = definition["files"][0]["columns"][1]
    assert column["value_type"] == expected_type
    assert column["nullable"] is True
    assert column["rule"] == (
        None
        if expected_type in {"null", "empty"}
        else {"kind": "choices", "values": [""]}
    )


@pytest.mark.parametrize(
    "values",
    [
        pytest.param(["", ""], id="empty-text"),
        pytest.param([None, ""], id="null-and-empty-text"),
    ],
)
def test_empty_samples_are_accepted_when_the_model_returns_unknown(
    template_samples, inference_result, settings, values
):
    # Supply an unresolved model response for an empty-text column.
    settings.OPENAI_API_KEY = "test-key"
    inference_result["files"][0]["columns"][1].update(value_type="unknown", rule=None)
    template_samples[0]["rows"] = [
        ["1", value, "2026-01-01", "POINT (139 35)", "a"] for value in values
    ]
    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(inference_result),
        model="test-model",
        id="test-response",
    )
    with patch("pipesets.template_analysis.OpenAI") as factory:
        factory.return_value.__enter__.return_value.responses.parse.return_value = (
            response
        )

        # Analyze the samples through the real response validation path.
        definition, _ = infer_template(template_samples)

    # Verify that empty text is accepted with constant empty-string generation.
    column = definition["files"][0]["columns"][1]
    assert column == {
        "name": "note",
        "value_type": "empty",
        "nullable": True,
        "rule": None,
    }
