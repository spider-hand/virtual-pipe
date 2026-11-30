import pytest

from pipesets import road_data
from pipesets.models.road import RoadDataSetup
from pipesets.tasks.road import prepare_road_data


@pytest.mark.django_db
def test_download_failure_prevents_import(client, monkeypatch, tmp_path):
    # Prepare a setup whose download fails and whose import must never start.
    monkeypatch.setattr(road_data, "DOWNLOADS", tmp_path)
    setup = RoadDataSetup.objects.create(region="kanto")

    def download_fails(_region):
        raise OSError("unavailable")

    def unexpected_import(_region):
        pytest.fail("Import should be skipped after download fails")

    monkeypatch.setattr("pipesets.tasks.road.download_roads", download_fails)
    monkeypatch.setattr("pipesets.tasks.road.import_roads", unexpected_import)

    # Run the queued road setup.
    prepare_road_data.run(setup.pk)

    # Fetch the road data status.
    job = client.get("/api/road-data/").json()["setup"]

    # Verify: The setup reports a download failure without importing roads.
    assert (job["status"], job["failure"]) == ("failed", "download")


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("cached_bytes", "expected_phases"),
    [
        pytest.param(b"extract", ["importing"], id="cached-extract-skips-download"),
        pytest.param(
            None, ["downloading", "importing"], id="missing-extract-requires-download"
        ),
        pytest.param(
            b"", ["downloading", "importing"], id="empty-extract-requires-download"
        ),
    ],
)
def test_setup_downloads_only_when_the_extract_is_missing_or_empty(
    monkeypatch, tmp_path, cached_bytes, expected_phases
):
    # Prepare the selected cache state and record the setup phases during download and import.
    monkeypatch.setattr(road_data, "DOWNLOADS", tmp_path)
    setup = RoadDataSetup.objects.create(region="kanto")
    path = tmp_path / "kanto.osm.pbf"
    if cached_bytes is not None:
        path.write_bytes(cached_bytes)

    phases = []

    def download(region):
        setup.refresh_from_db()
        phases.append(setup.status)
        assert region == "kanto"
        path.write_bytes(b"extract")

    def import_extract(region):
        setup.refresh_from_db()
        phases.append(setup.status)
        assert region == "kanto"
        assert path.read_bytes() == b"extract"

    monkeypatch.setattr("pipesets.tasks.road.download_roads", download)
    monkeypatch.setattr("pipesets.tasks.road.import_roads", import_extract)

    # Run the queued road setup.
    prepare_road_data.run(setup.pk)

    setup.refresh_from_db()

    # Verify: Setup succeeds and downloads only when no usable cached extract exists.
    assert (setup.status, phases) == ("succeeded", expected_phases)
