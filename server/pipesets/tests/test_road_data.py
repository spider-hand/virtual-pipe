import io
import subprocess

import pytest
from django.db import IntegrityError, connection

from pipesets import road_data


def test_download_preserves_cached_extract_when_checksum_does_not_match(
    monkeypatch, tmp_path
):
    # Keep a cached extract and serve a replacement whose checksum does not match.
    monkeypatch.setattr(road_data, "DOWNLOADS", tmp_path)
    cached = tmp_path / "shikoku.osm.pbf"
    cached.write_bytes(b"previous extract")
    extract = io.BytesIO(b"broken extract")
    extract.url = "https://download.geofabrik.de/shikoku.osm.pbf"
    responses = iter([extract, io.BytesIO(b"wrong-checksum")])
    monkeypatch.setattr(road_data, "urlopen", lambda *_args, **_kwargs: next(responses))

    # Verify: Checksum validation fails without replacing the cache or leaving temporary downloads.
    with pytest.raises(ValueError, match="Checksum verification failed"):
        road_data.download_roads("shikoku")

    # Verify that the original cached extract is unchanged and no temporary file remains.
    assert cached.read_bytes() == b"previous extract"
    assert list(tmp_path.iterdir()) == [cached]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "unusable_import",
    [
        pytest.param("empty", id="empty-import-keeps-active-roads"),
        pytest.param("duplicate_ids", id="duplicate-ids-keep-active-roads"),
        pytest.param("importer_failure", id="importer-crash-keeps-active-roads"),
    ],
)
def test_failed_import_preserves_active_roads_and_region(
    monkeypatch, tmp_path, unusable_import
):
    # Keep active Shikoku roads and simulate an unusable Kanto import.
    monkeypatch.setattr(road_data, "DOWNLOADS", tmp_path)
    (tmp_path / "kanto.osm.pbf").write_bytes(b"extract")
    with connection.cursor() as cursor:
        cursor.execute("CREATE SCHEMA IF NOT EXISTS osm")
        cursor.execute("CREATE TABLE osm.roads (osm_id bigint PRIMARY KEY)")
        cursor.execute("INSERT INTO osm.roads VALUES (21)")
        cursor.execute("COMMENT ON TABLE osm.roads IS 'shikoku'")

    def import_extract(*_args, **_kwargs):
        if unusable_import == "importer_failure":
            raise subprocess.CalledProcessError(1, "osm2pgsql")

        with connection.cursor() as cursor:
            cursor.execute("CREATE TABLE osm_import.roads (osm_id bigint)")
            if unusable_import == "duplicate_ids":
                cursor.execute("INSERT INTO osm_import.roads VALUES (1), (1)")

    monkeypatch.setattr(road_data.subprocess, "run", import_extract)

    # Verify: The failed import leaves the active region and its original road rows intact.
    with pytest.raises((ValueError, IntegrityError, subprocess.CalledProcessError)):
        road_data.import_roads("kanto")

    # Verify that the active region and its original road rows are unchanged.
    assert road_data.get_coverage() == {"has_roads": True, "active_region": "shikoku"}
    with connection.cursor() as cursor:
        cursor.execute("SELECT osm_id FROM osm.roads")
        assert cursor.fetchall() == [(21,)]
