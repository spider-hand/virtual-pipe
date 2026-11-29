from uuid import uuid4

import pytest

from pipesets.models.template import Template

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "status",
    [
        Template.Status.UPLOADING,
        Template.Status.QUEUED,
        Template.Status.ANALYZING,
        Template.Status.SUCCEEDED,
    ],
)
def test_get_template_status_returns_current_state(client, status):
    template = Template.objects.create(name="Mains", file_count=1, status=status)

    response = client.get(f"/api/templates/{template.id}/")

    assert response.status_code == 200
    assert response.json() == {"id": str(template.id), "status": status}


def test_get_template_status_includes_the_analysis_failure_reason(client):
    template = Template.objects.create(
        name="Mains",
        file_count=1,
        status=Template.Status.FAILED,
        failure_reason="The sample file is malformed.",
    )

    response = client.get(f"/api/templates/{template.id}/")

    assert response.status_code == 200
    assert response.json() == {
        "id": str(template.id),
        "status": "failed",
        "failure_reason": "The sample file is malformed.",
    }


def test_get_template_status_omits_an_empty_failure_reason_for_a_failed_template(
    client,
):
    template = Template.objects.create(
        name="Mains", file_count=1, status=Template.Status.FAILED
    )

    response = client.get(f"/api/templates/{template.id}/")

    assert response.status_code == 200
    assert response.json() == {"id": str(template.id), "status": "failed"}


def test_get_template_status_returns_not_found_for_an_unknown_id(client):
    response = client.get(f"/api/templates/{uuid4()}/")

    assert response.status_code == 404
    assert response.json() == {"detail": "Template not found."}


def test_get_template_status_returns_not_found_for_an_invalid_uuid(client):
    response = client.get("/api/templates/not-a-uuid/")

    assert response.status_code == 404
