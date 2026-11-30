from unittest.mock import patch
from uuid import uuid4

import pytest

from pipesets.models import Generation

pytestmark = pytest.mark.django_db(transaction=True)


def test_list_generations_returns_successful_datasets_with_area_and_spatial_files(
    client, template
):
    # Create successful and unfinished generations with spatial and nonspatial files and partial area metadata.
    template.definition = {
        "files": [
            {"filename": "lines.csv", "columns": [{"rule": {"kind": "geometry"}}]},
            {"filename": "details.csv", "columns": [{"rule": {"kind": "foreign_key"}}]},
            {"filename": "points.parquet", "columns": [{"rule": {"kind": "geometry"}}]},
        ]
    }
    template.save()
    older = Generation.objects.create(
        name="Same", template=template, district_id="13101", status="succeeded"
    )
    newer = Generation.objects.create(
        name="Same", template=template, prefecture_id="13", status="succeeded"
    )
    for status in ["queued", "generating", "failed"]:
        Generation.objects.create(
            name="Other", template=template, district_id="13101", status=status
        )

    area = {
        "code": "13",
        "label": "東京都",
        "label_en": "Tokyo",
        "bounds": [139, 35, 140, 36],
    }
    with patch(
        "pipesets.views.generation.get_generation_areas", return_value={"13": area}
    ) as lookup:
        # Fetch the available generated datasets.
        response = client.get("/api/generations/")

    # Verify: Only successful datasets are listed newest first with available area metadata and spatial filenames.
    assert response.status_code == 200
    results = response.json()
    assert [result["id"] for result in results] == [str(newer.id), str(older.id)]
    assert results[0] == {
        "id": str(newer.id),
        "name": "Same",
        "created_at": results[0]["created_at"],
        "district_id": "",
        "prefecture_id": "13",
        "area": area,
        "files": ["lines.csv", "points.parquet"],
    }
    assert results[1]["area"] is None
    lookup.assert_called_once_with({"13101"}, {"13"})


def test_list_generations_orders_equal_creation_times_by_id(client, template):
    # Create successful generations with identical timestamps and distinct IDs.
    from django.utils import timezone

    ids = [uuid4(), uuid4()]
    for id in ids:
        Generation.objects.create(
            id=id,
            name="Same",
            template=template,
            district_id="13101",
            status="succeeded",
        )
    Generation.objects.update(created_at=timezone.now())

    with patch("pipesets.views.generation.get_generation_areas", return_value={}):
        # Fetch the available generated datasets.
        response = client.get("/api/generations/")

    # Verify: Generations with equal creation times are ordered by ID.
    assert [result["id"] for result in response.json()] == sorted(str(id) for id in ids)


def test_list_generations_returns_an_empty_list_when_no_datasets_succeeded(client):
    # Fetch the available generated datasets.
    response = client.get("/api/generations/")

    # Verify: The response contains no datasets.
    assert response.json() == []


def test_list_generations_remains_available_when_the_area_catalog_is_unavailable(
    client, template
):
    # Create a successful generation and make area lookup fail.
    Generation.objects.create(
        name="Sample", template=template, district_id="13101", status="succeeded"
    )

    with patch("pipesets.views.generation.get_generation_areas", side_effect=OSError):
        # Fetch the available generated datasets.
        response = client.get("/api/generations/")

    # Verify: The dataset list succeeds with null area metadata.
    assert response.status_code == 200
    assert response.json()[0]["area"] is None
    assert response.json()[0]["district_id"] == "13101"
