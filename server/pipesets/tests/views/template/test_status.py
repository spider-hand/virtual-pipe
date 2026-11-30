from uuid import uuid4

import pytest

from pipesets.models.template import Template

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "status",
    [
        pytest.param(Template.Status.UPLOADING, id="upload-progress-is-reported"),
        pytest.param(Template.Status.QUEUED, id="queued-progress-is-reported"),
        pytest.param(Template.Status.ANALYZING, id="analysis-progress-is-reported"),
        pytest.param(Template.Status.SUCCEEDED, id="success-is-reported"),
    ],
)
def test_get_template_status_returns_current_state(client, status):
    # Create a template in the selected state.
    template = Template.objects.create(name="Mains", file_count=1, status=status)

    # Fetch the current template status.
    response = client.get(f"/api/templates/{template.id}/")

    # Verify: The response identifies the template and reports its current state.
    assert response.status_code == 200
    assert response.json() == {"id": str(template.id), "status": status}


def test_get_template_status_includes_the_analysis_failure_reason(client):
    # Create a failed template with an analysis failure reason.
    template = Template.objects.create(
        name="Mains",
        file_count=1,
        status=Template.Status.FAILED,
        failure_reason="The sample file is malformed.",
    )

    # Fetch the current template status.
    response = client.get(f"/api/templates/{template.id}/")

    # Verify: The failed state includes its analysis failure reason.
    assert response.status_code == 200
    assert response.json() == {
        "id": str(template.id),
        "status": "failed",
        "failure_reason": "The sample file is malformed.",
    }


def test_get_template_status_omits_an_empty_failure_reason_for_a_failed_template(
    client,
):
    # Create a failed template without a failure reason.
    template = Template.objects.create(
        name="Mains", file_count=1, status=Template.Status.FAILED
    )

    # Fetch the current template status.
    response = client.get(f"/api/templates/{template.id}/")

    # Verify: The failed state omits the empty failure reason.
    assert response.status_code == 200
    assert response.json() == {"id": str(template.id), "status": "failed"}


@pytest.mark.parametrize(
    "template_id, expected_body",
    [
        pytest.param(
            str(uuid4()),
            {"detail": "Template not found."},
            id="missing-template-returns-not-found",
        ),
        pytest.param("not-a-uuid", None, id="malformed-id-returns-not-found"),
    ],
)
def test_get_template_status_returns_not_found(client, template_id, expected_body):
    # Fetch the current template status for an ID that does not identify a saved record.
    response = client.get(f"/api/templates/{template_id}/")

    # Verify: The request returns 404 for an unknown or malformed template ID.
    assert response.status_code == 404
    if expected_body is not None:
        assert response.json() == expected_body
