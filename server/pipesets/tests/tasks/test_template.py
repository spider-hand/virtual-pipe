from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from openai import APIConnectionError, APITimeoutError, RateLimitError

from pipesets.models import Template
from pipesets.models.template_contract import (
    Inference,
)
from pipesets.tasks.template import analyze_template
from pipesets.template_analysis import AnalysisError
from pipesets.tests.template_helpers import column, stored_file


@pytest.mark.django_db
@pytest.mark.parametrize(
    "has_saved_definition",
    [
        pytest.param(False, id="failed-analysis-keeps-definition-absent"),
        pytest.param(True, id="failed-analysis-preserves-saved-definition"),
    ],
)
def test_unresolved_analysis_fails_without_replacing_saved_results(
    template_samples, inference_result, settings, has_saved_definition
):
    # Prepare an unresolved analysis response and optionally retain earlier saved results.
    settings.OPENAI_API_KEY = "test-key"
    definition = deepcopy(inference_result) if has_saved_definition else None
    metadata = {"model": "previous-model"} if has_saved_definition else {}
    template = Template.objects.create(
        name="Samples",
        file_count=2,
        status="queued",
        definition=definition,
        analysis_metadata=metadata,
    )
    inference_result["files"][1]["columns"][0]["rule"] = None
    template_samples[1]["rows"] = [["sensitive-cell-value"]]

    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(inference_result),
        model="test-model",
        id="resp-test",
    )
    with (
        patch("pipesets.tasks.template.load_samples", return_value=template_samples),
        patch("pipesets.template_analysis.OpenAI") as factory,
    ):
        factory.return_value.__enter__.return_value.responses.parse.return_value = (
            response
        )

        # Run the template analysis job.
        analyze_template(str(template.id))

    template.refresh_from_db()

    # Verify: Failure identifies the unresolved column without exposing samples or replacing saved results.
    assert template.status == "failed"
    assert "equipment.parquet: asset_id" in template.failure_reason
    assert "rule" in template.failure_reason
    assert "sensitive-cell-value" not in template.failure_reason
    assert template.definition == definition
    assert template.analysis_metadata == metadata


@pytest.mark.django_db
def test_analysis_job_saves_results_once_and_preserves_uploads(
    template_storage, inference_result, settings
):
    # Store an uploaded sample and provide a complete analysis response.
    settings.OPENAI_API_KEY = "test-key"
    template = Template.objects.create(name="Samples", file_count=1, status="queued")
    inference_result["files"] = inference_result["files"][:1]
    columns = inference_result["files"][0]["columns"]

    header = ",".join(c["name"] for c in columns)
    row = ",".join(["0001", "hello", "", "POINT (139 35)", ""])
    stored_file(template_storage, template, "assets.csv", f"{header}\n{row}\n".encode())

    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(inference_result),
        model="gpt-6.1-sol",
        id="resp-test",
    )
    with patch("pipesets.template_analysis.OpenAI") as factory:
        client = factory.return_value.__enter__.return_value
        client.responses.parse.return_value = response

        # Run the template analysis job.
        analyze_template(str(template.id))

        # Run the template analysis job.
        analyze_template(str(template.id))

    template.refresh_from_db()

    # Verify: Analysis succeeds once, saves source metadata and columns, and retains the uploaded sample.
    assert template.status == "succeeded"
    assert template.definition["files"][0]["source_row_count"] == 1
    assert template.analysis_metadata["response_id"] == "resp-test"
    assert template.definition["files"][0]["columns"] == columns
    client.responses.parse.assert_called_once()
    template_storage.delete_object.assert_not_called()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "primary_key",
    [
        pytest.param(None, id="unlinked-file-without-key-is-rejected"),
        pytest.param("asset_id", id="unlinked-file-with-key-is-rejected"),
    ],
)
@pytest.mark.parametrize(
    "has_saved_definition",
    [
        pytest.param(False, id="failed-analysis-keeps-definition-absent"),
        pytest.param(True, id="failed-analysis-preserves-saved-definition"),
    ],
)
def test_files_without_geometry_or_foreign_keys_fail_analysis_without_replacing_saved_results(
    template_samples, inference_result, settings, primary_key, has_saved_definition
):
    # Provide an unlinked nonspatial file, optionally retaining earlier saved results.
    settings.OPENAI_API_KEY = "test-key"
    definition = deepcopy(inference_result) if has_saved_definition else None
    metadata = {"model": "previous-model"} if has_saved_definition else {}
    template = Template.objects.create(
        name="Samples",
        file_count=2,
        status="queued",
        definition=definition,
        analysis_metadata=metadata,
    )
    inference_result["files"][1]["primary_key"] = primary_key
    inference_result["files"][1]["columns"][0]["rule"] = {"kind": "sequence"}

    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(inference_result),
        model="test-model",
        id="resp-test",
    )
    with (
        patch("pipesets.tasks.template.load_samples", return_value=template_samples),
        patch("pipesets.template_analysis.OpenAI") as factory,
    ):
        factory.return_value.__enter__.return_value.responses.parse.return_value = (
            response
        )

        # Run the template analysis job.
        analyze_template(str(template.id))

    template.refresh_from_db()

    # Verify: Analysis identifies the unlinked file and preserves the previous definition and metadata.
    assert template.status == "failed"
    assert template.failure_reason == (
        "A geometry column or foreign key column is required for equipment.parquet."
    )
    assert template.definition == definition
    assert template.analysis_metadata == metadata


@pytest.mark.django_db
@pytest.mark.parametrize(
    "has_saved_definition",
    [
        pytest.param(False, id="failed-analysis-keeps-definition-absent"),
        pytest.param(True, id="failed-analysis-preserves-saved-definition"),
    ],
)
def test_multiple_foreign_key_columns_fail_analysis_without_replacing_saved_results(
    template_samples,
    inference_result,
    settings,
    has_saved_definition,
):
    # Provide two foreign key columns, optionally retaining earlier saved results.
    foreign_key_count = 2
    settings.OPENAI_API_KEY = "test-key"
    definition = deepcopy(inference_result) if has_saved_definition else None
    metadata = {"model": "previous-model"} if has_saved_definition else {}
    template = Template.objects.create(
        name="Samples",
        file_count=2,
        status="queued",
        definition=definition,
        analysis_metadata=metadata,
    )
    columns = inference_result["files"][1]["columns"]
    for index in range(1, foreign_key_count):
        columns.append(column(f"asset_id_{index}", rule=deepcopy(columns[0]["rule"])))

    template_samples[1]["column_names"] = [c["name"] for c in columns]

    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(inference_result),
        model="test-model",
        id="resp-test",
    )
    with (
        patch("pipesets.tasks.template.load_samples", return_value=template_samples),
        patch("pipesets.template_analysis.OpenAI") as factory,
    ):
        factory.return_value.__enter__.return_value.responses.parse.return_value = (
            response
        )

        # Run the template analysis job.
        analyze_template(str(template.id))

    template.refresh_from_db()

    # Verify: Analysis identifies every unsupported foreign key column and preserves saved results.
    assert template.status == "failed"
    assert template.failure_reason == (
        "Multiple foreign key columns are unsupported for equipment.parquet: "
        f"{', '.join(c['name'] for c in columns)}."
    )
    assert template.definition == definition
    assert template.analysis_metadata == metadata


@pytest.mark.django_db
@pytest.mark.parametrize(
    "has_saved_definition",
    [
        pytest.param(False, id="failed-analysis-keeps-definition-absent"),
        pytest.param(True, id="failed-analysis-preserves-saved-definition"),
    ],
)
def test_multiple_geometry_columns_fail_analysis_without_replacing_saved_results(
    template_storage, inference_result, settings, has_saved_definition
):
    # Upload a sample with two geometry columns, optionally retaining earlier saved results.
    geometry_count = 2
    settings.OPENAI_API_KEY = "test-key"
    definition = deepcopy(inference_result) if has_saved_definition else None
    metadata = {"model": "previous-model"} if has_saved_definition else {}
    template = Template.objects.create(
        name="Samples",
        file_count=1,
        status="queued",
        definition=definition,
        analysis_metadata=metadata,
    )
    inference_result["files"] = inference_result["files"][:1]
    columns = inference_result["files"][0]["columns"]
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
    stored_file(template_storage, template, "assets.csv", f"{header}\n".encode())

    response = SimpleNamespace(
        status="completed",
        output_parsed=Inference.model_validate(inference_result),
        model="test-model",
        id="resp-test",
    )
    with patch("pipesets.template_analysis.OpenAI") as factory:
        factory.return_value.__enter__.return_value.responses.parse.return_value = (
            response
        )

        # Run the template analysis job.
        analyze_template(str(template.id))

    template.refresh_from_db()

    # Verify: Analysis identifies every unsupported geometry column and preserves saved results and uploads.
    assert template.status == "failed"
    assert "Multiple geometry columns" in template.failure_reason
    assert "assets.csv" in template.failure_reason
    for name in geometry_names:
        assert name in template.failure_reason

    assert template.definition == definition
    assert template.analysis_metadata == metadata
    template_storage.delete_object.assert_not_called()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "error",
    [
        pytest.param(
            AnalysisError("OPENAI_API_KEY is not configured for the worker."),
            id="missing-credentials-fail-safely",
        ),
        pytest.param(
            APITimeoutError(request=httpx.Request("POST", "https://api.openai.com")),
            id="timeout-fails-safely",
        ),
        pytest.param(
            APIConnectionError(request=httpx.Request("POST", "https://api.openai.com")),
            id="connection-failure-fails-safely",
        ),
        pytest.param(
            RateLimitError(
                "sensitive body",
                response=httpx.Response(
                    429, request=httpx.Request("POST", "https://api.openai.com")
                ),
                body=None,
            ),
            id="rate-limit-fails-safely",
        ),
        pytest.param(
            ValueError("sensitive sample"), id="unexpected-error-hides-sample"
        ),
    ],
)
def test_failed_analysis_records_safe_failure_without_a_definition(error):
    # Queue a template and make analysis raise the selected error.
    template = Template.objects.create(name="Samples", file_count=1, status="queued")
    with (
        patch("pipesets.tasks.template.load_samples", return_value=[]),
        patch("pipesets.tasks.template.infer_template", side_effect=error),
    ):
        # Run the template analysis job.
        analyze_template(str(template.id))

    template.refresh_from_db()

    # Verify: Failure is recorded without leaking sensitive details or saving a definition.
    assert template.status == "failed"
    assert template.failure_reason
    assert "sensitive" not in template.failure_reason
    assert template.definition is None


@pytest.mark.django_db
@pytest.mark.parametrize(
    "status",
    [
        pytest.param("uploading", id="uploading-template-is-not-analyzed"),
        pytest.param("analyzing", id="running-analysis-is-not-restarted"),
        pytest.param("succeeded", id="successful-analysis-is-not-restarted"),
        pytest.param("failed", id="failed-analysis-is-not-restarted"),
    ],
)
def test_analysis_ignores_jobs_that_are_not_queued(status):
    # Prepare a template outside the queued state and watch for sample loading.
    template = Template.objects.create(name="Samples", file_count=1, status=status)
    with patch("pipesets.tasks.template.load_samples") as load:
        # Run the template analysis job.
        analyze_template(str(template.id))

    # Verify that the ignored job does not load sample files.
    load.assert_not_called()
