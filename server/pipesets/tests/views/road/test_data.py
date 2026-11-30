import pytest
from django.db import connection

from pipesets import road_data


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("table_exists", "comment", "active_region"),
    [
        pytest.param(False, None, None, id="missing-table-has-no-coverage"),
        pytest.param(True, None, None, id="legacy-table-has-unknown-region"),
        pytest.param(True, "shikoku", "shikoku", id="annotated-table-reports-region"),
    ],
)
def test_road_data_reports_current_coverage(
    client, tmp_path, monkeypatch, table_exists, comment, active_region
):
    # Prepare the selected road table state and an empty download directory.
    monkeypatch.setattr(road_data, "DOWNLOADS", tmp_path)

    if table_exists:
        with connection.cursor() as cursor:
            cursor.execute("CREATE SCHEMA IF NOT EXISTS osm")
            cursor.execute("CREATE TABLE osm.roads (osm_id bigint)")
            if comment:
                cursor.execute("COMMENT ON TABLE osm.roads IS 'shikoku'")

    # Fetch the road data status.
    response = client.get("/api/road-data/")

    # Verify: The response describes the current coverage, active region, and available setup options.
    assert response.status_code == 200
    assert response.json() == {
        "has_roads": table_exists,
        "active_region": active_region,
        "regions": list(road_data.REGIONS),
        "cached_regions": [],
        "setup": None,
    }


@pytest.mark.django_db
def test_road_data_lists_only_complete_cached_extracts(client, monkeypatch, tmp_path):
    # Create a complete extract, an empty extract, and a partial download.
    monkeypatch.setattr(road_data, "DOWNLOADS", tmp_path)
    (tmp_path / "shikoku.osm.pbf").write_bytes(b"extract")
    (tmp_path / "kanto.osm.pbf").touch()
    (tmp_path / "tohoku.osm.pbf.partial").write_bytes(b"partial")

    # Fetch the road data status.
    response = client.get("/api/road-data/")

    # Verify: Only the complete nonempty extract is listed as cached.
    assert response.json()["cached_regions"] == ["shikoku"]
