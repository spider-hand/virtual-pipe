from uuid import uuid4

import pytest

from pipesets.models import Generation

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize(
    "status",
    [
        pytest.param("queued", id="queued-progress-is-reported"),
        pytest.param("generating", id="generation-progress-is-reported"),
        pytest.param("succeeded", id="success-is-reported"),
        pytest.param("failed", id="failure-is-reported"),
    ],
)
def test_get_generation_status_returns_the_current_state(client, template, status):
    # Create a generation in the selected state.
    generation = Generation.objects.create(
        name="生成データ", template=template, district_id="13101", status=status
    )

    # Fetch the current generation status.
    response = client.get(f"/api/generations/{generation.id}/")

    # Verify: The response identifies the generation and reports its current state.
    assert response.status_code == 200
    assert response.json() == {"id": str(generation.id), "status": status}


def test_get_generation_status_includes_the_failure_reason(client, template):
    # Create a failed generation with a failure reason.
    generation = Generation.objects.create(
        name="生成データ",
        template=template,
        district_id="13101",
        status="failed",
        failure_reason="The generation queue is unavailable.",
    )

    # Fetch the current generation status.
    response = client.get(f"/api/generations/{generation.id}/")

    # Verify: The response includes the failed state and its failure reason.
    assert response.json() == {
        "id": str(generation.id),
        "status": "failed",
        "failure_reason": generation.failure_reason,
    }


@pytest.mark.parametrize(
    "generation_id",
    [
        pytest.param(str(uuid4()), id="missing-generation-returns-not-found"),
        pytest.param("invalid", id="malformed-id-returns-not-found"),
    ],
)
def test_get_generation_status_returns_not_found(client, generation_id):
    # Fetch the current generation status for an ID that does not identify a saved record.
    response = client.get(f"/api/generations/{generation_id}/")

    # Verify: The request returns 404 for an unknown or malformed generation ID.
    assert response.status_code == 404
