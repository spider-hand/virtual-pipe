import pytest
from django.db import connection

from pipesets import road_data


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("table_exists", "comment", "active_region"),
    [(False, None, None), (True, None, None), (True, "shikoku", "shikoku")],
    ids=["missing", "legacy", "known"],
)
def test_road_data_reports_current_coverage(
    client, tmp_path, monkeypatch, table_exists, comment, active_region
):
    monkeypatch.setattr(road_data, "DOWNLOADS", tmp_path)

    if table_exists:
        with connection.cursor() as cursor:
            cursor.execute("CREATE SCHEMA IF NOT EXISTS osm")
            cursor.execute("CREATE TABLE osm.roads (osm_id bigint)")
            if comment:
                cursor.execute("COMMENT ON TABLE osm.roads IS 'shikoku'")

    response = client.get("/api/road-data/")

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
    monkeypatch.setattr(road_data, "DOWNLOADS", tmp_path)
    (tmp_path / "shikoku.osm.pbf").write_bytes(b"extract")
    (tmp_path / "kanto.osm.pbf").touch()
    (tmp_path / "tohoku.osm.pbf.partial").write_bytes(b"partial")

    assert client.get("/api/road-data/").json()["cached_regions"] == ["shikoku"]
