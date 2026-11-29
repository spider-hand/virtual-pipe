import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from pipesets.models.template_contract import (
    Inference,
)
from pipesets.template_analysis import PROMPT, AnalysisError, infer_template


@pytest.mark.parametrize("nullable", [False, True])
def test_analysis_combines_inferred_rules_with_trusted_source_metadata(
    template_samples, inference_result, settings, nullable
):
    settings.OPENAI_API_KEY = "test-key"
    settings.OPENAI_MODEL = "gpt-6.1-sol"
    inference_result["files"][0]["columns"][-1]["nullable"] = nullable

    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(inference_result),
        model="gpt-6.1-sol",
        id="resp-test",
    )
    with patch("pipesets.template_analysis.OpenAI") as factory:
        client = factory.return_value.__enter__.return_value
        client.responses.parse.return_value = response
        definition, metadata = infer_template(template_samples)

    args = client.responses.parse.call_args.kwargs
    assert args["store"] is False
    assert args["model"] == "gpt-6.1-sol"
    assert args["instructions"] == PROMPT
    assert args["text_format"] is Inference
    assert len(args["input"]) == 1
    assert args["input"][0]["role"] == "user"
    assert json.loads(args["input"][0]["content"]) == template_samples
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
def test_analysis_rejects_incomplete_or_refused_output(
    status, template_samples, settings
):
    settings.OPENAI_API_KEY = "test-key"
    with patch("pipesets.template_analysis.OpenAI") as factory:
        factory.return_value.__enter__.return_value.responses.parse.return_value = (
            SimpleNamespace(status=status, output_parsed=None)
        )
        with pytest.raises(AnalysisError):
            infer_template(template_samples)


def test_analysis_requires_worker_credentials(template_samples, settings):
    settings.OPENAI_API_KEY = ""
    with pytest.raises(AnalysisError, match="OPENAI_API_KEY"):
        infer_template(template_samples)
