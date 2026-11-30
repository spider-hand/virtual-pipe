import pytest
from django.db import connection
from kombu.exceptions import OperationalError

from pipesets.models.road import RoadDataSetup
from pipesets.tasks.road import prepare_road_data


@pytest.mark.django_db
def test_setup_rejects_unsupported_region(client):
    # Submit the road setup request for an unsupported region.
    response = client.post("/api/road-data/setups/", {"region": "../osaka"})

    # Verify: The request returns 400 without creating a setup.
    assert response.status_code == 400
    assert not RoadDataSetup.objects.exists()


@pytest.mark.django_db
def test_setup_accepts_only_one_region_at_a_time(client, monkeypatch):
    # Record queued jobs without starting the worker.
    queued = []
    monkeypatch.setattr(
        prepare_road_data, "apply_async", lambda args, **kwargs: queued.extend(args)
    )

    # Request the first region setup.
    first = client.post("/api/road-data/setups/", {"region": "shikoku"})

    # Request a competing region while the first setup is queued.
    second = client.post("/api/road-data/setups/", {"region": "kanto"})

    # Verify: The first setup is queued and the competing request returns 409 without a second job.
    assert first.status_code == 202
    assert first.json()["status"] == "queued"
    assert second.status_code == 409
    assert queued == [first.json()["id"]]


@pytest.mark.django_db
def test_setup_can_be_retried_after_queue_failure(client, monkeypatch):
    # Make publication of the road setup job fail.
    def unavailable(*_args, **_kwargs):
        raise OperationalError("unavailable")

    monkeypatch.setattr(prepare_road_data, "apply_async", unavailable)

    # Submit the road setup request.
    response = client.post("/api/road-data/setups/", {"region": "shikoku"})

    # Verify: The queue failure is reported and recorded on the setup.
    assert response.status_code == 503

    # Fetch the road data status.
    job = client.get("/api/road-data/").json()["setup"]
    assert (job["status"], job["failure"]) == ("failed", "queue")

    # Restore queue availability before retrying the same region.
    monkeypatch.setattr(prepare_road_data, "apply_async", lambda **kwargs: None)

    # Submit the road setup request.
    response = client.post("/api/road-data/setups/", {"region": "shikoku"})

    # Verify that the retry is accepted.
    assert response.status_code == 202


@pytest.mark.django_db
def test_setup_rejects_the_already_active_region(client):
    # Mark Shikoku as the currently imported road region.
    with connection.cursor() as cursor:
        cursor.execute("CREATE SCHEMA IF NOT EXISTS osm")
        cursor.execute("CREATE TABLE osm.roads (osm_id bigint)")
        cursor.execute("COMMENT ON TABLE osm.roads IS 'shikoku'")

    # Submit the road setup request.
    response = client.post("/api/road-data/setups/", {"region": "shikoku"})

    # Verify: The request returns 409 without creating a setup for the active region.
    assert response.status_code == 409
    assert not RoadDataSetup.objects.exists()
