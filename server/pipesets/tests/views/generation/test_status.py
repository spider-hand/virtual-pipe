from uuid import uuid4

import pytest

from pipesets.models import Generation

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("status", Generation.Status.values)
def test_get_generation_status_returns_the_current_state(client, template, status):
    generation = Generation.objects.create(
        name="生成データ", template=template, district_id="13101", status=status
    )

    response = client.get(f"/api/generations/{generation.id}/")

    assert response.status_code == 200
    assert response.json() == {"id": str(generation.id), "status": status}


def test_get_generation_status_includes_the_failure_reason(client, template):
    generation = Generation.objects.create(
        name="生成データ",
        template=template,
        district_id="13101",
        status="failed",
        failure_reason="The generation queue is unavailable.",
    )

    response = client.get(f"/api/generations/{generation.id}/")

    assert response.json() == {
        "id": str(generation.id),
        "status": "failed",
        "failure_reason": generation.failure_reason,
    }


@pytest.mark.parametrize("generation_id", [str(uuid4()), "invalid"])
def test_get_generation_status_returns_not_found(client, generation_id):
    assert client.get(f"/api/generations/{generation_id}/").status_code == 404
