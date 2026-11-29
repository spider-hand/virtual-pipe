import pytest
from django.db import connection
from kombu.exceptions import OperationalError

from pipesets.models.road import RoadDataSetup
from pipesets.tasks.road import prepare_road_data


@pytest.mark.django_db
def test_setup_rejects_unsupported_region(client):
    response = client.post("/api/road-data/setups/", {"region": "../osaka"})

    assert response.status_code == 400
    assert not RoadDataSetup.objects.exists()


@pytest.mark.django_db
def test_setup_accepts_only_one_region_at_a_time(client, monkeypatch):
    queued = []
    monkeypatch.setattr(
        prepare_road_data, "apply_async", lambda args, **kwargs: queued.extend(args)
    )

    first = client.post("/api/road-data/setups/", {"region": "shikoku"})
    second = client.post("/api/road-data/setups/", {"region": "kanto"})

    assert first.status_code == 202
    assert first.json()["status"] == "queued"
    assert second.status_code == 409
    assert queued == [first.json()["id"]]


@pytest.mark.django_db
def test_setup_can_be_retried_after_queue_failure(client, monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise OperationalError("unavailable")

    monkeypatch.setattr(prepare_road_data, "apply_async", unavailable)
    response = client.post("/api/road-data/setups/", {"region": "shikoku"})

    assert response.status_code == 503
    job = client.get("/api/road-data/").json()["setup"]
    assert (job["status"], job["failure"]) == ("failed", "queue")

    monkeypatch.setattr(prepare_road_data, "apply_async", lambda **kwargs: None)
    assert (
        client.post("/api/road-data/setups/", {"region": "shikoku"}).status_code == 202
    )


@pytest.mark.django_db
def test_setup_rejects_the_already_active_region(client):
    with connection.cursor() as cursor:
        cursor.execute("CREATE SCHEMA IF NOT EXISTS osm")
        cursor.execute("CREATE TABLE osm.roads (osm_id bigint)")
        cursor.execute("COMMENT ON TABLE osm.roads IS 'shikoku'")

    response = client.post("/api/road-data/setups/", {"region": "shikoku"})

    assert response.status_code == 409
    assert not RoadDataSetup.objects.exists()
