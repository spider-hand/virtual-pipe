from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import connection
from kombu.exceptions import OperationalError
from rest_framework.test import APIClient

from pipesets.models import Entity, Generation, Template
from pipesets.tasks.generation import generate_dataset

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def template():
    return Template.objects.create(
        name="Mains",
        file_count=1,
        status=Template.Status.SUCCEEDED,
        definition={"files": [{"filename": "mains.csv"}]},
    )


@pytest.fixture
def publish():
    with patch("pipesets.views.generation.generate_dataset.apply_async") as publish:
        yield publish


@pytest.mark.parametrize("area", [{"district_id": "01101"}, {"prefecture_id": "01"}])
def test_create_generation_queues_the_selected_template_and_area_after_commit(
    client, template, publish, area
):
    def verify_committed(*, args, retry):
        assert not connection.in_atomic_block
        generation = Generation.objects.get(pk=args[0])
        assert generation.name == "生成データ"
        assert generation.template == template
        assert generation.status == "queued"
        assert retry is False

    publish.side_effect = verify_committed

    response = client.post(
        "/api/generations/",
        {"name": "生成データ", "template_id": str(template.id), **area},
        format="json",
    )

    assert response.status_code == 201
    generation = Generation.objects.get()
    assert response.json() == {"id": str(generation.id), "status": "queued"}
    assert generation.district_id == area.get("district_id", "")
    assert generation.prefecture_id == area.get("prefecture_id", "")
    assert not Entity.objects.exists()
    publish.assert_called_once_with(args=[str(generation.id)], retry=False)


@pytest.mark.parametrize(
    "area",
    [
        {"district_id": "13101", "prefecture_id": "13"},
        {"district_id": "1234"},
        {"district_id": "１２３４５"},
        {"district_id": "abcde"},
        {"district_id": "13101\n"},
        {"district_id": 13101},
        {"prefecture_id": "1"},
        {"prefecture_id": "123"},
        {"prefecture_id": None},
    ],
)
def test_create_generation_rejects_invalid_area_selection(
    client, template, publish, area
):
    response = client.post(
        "/api/generations/",
        {"name": "生成データ", "template_id": str(template.id), **area},
        format="json",
    )

    assert response.status_code == 400
    assert not Generation.objects.exists()
    publish.assert_not_called()


@pytest.mark.parametrize("area", [{}, {"district_id": "", "prefecture_id": ""}])
def test_create_generation_requires_an_area(client, template, publish, area):
    response = client.post(
        "/api/generations/",
        {"name": "生成データ", "template_id": str(template.id), **area},
        format="json",
    )

    assert response.status_code == 400
    assert not Generation.objects.exists()
    publish.assert_not_called()


@pytest.mark.parametrize("status", ["uploading", "queued", "analyzing", "failed"])
def test_create_generation_requires_a_successfully_analyzed_template(
    client, template, publish, status
):
    template.status = status
    template.save()

    response = client.post(
        "/api/generations/",
        {"name": "生成データ", "template_id": str(template.id), "district_id": "13101"},
        format="json",
    )

    assert response.status_code == 400
    assert not Generation.objects.exists()
    publish.assert_not_called()


@pytest.mark.parametrize("definition", [None, {}])
def test_create_generation_requires_a_saved_definition(
    client, template, publish, definition
):
    template.definition = definition
    template.save()

    response = client.post(
        "/api/generations/",
        {"name": "生成データ", "template_id": str(template.id), "district_id": "13101"},
        format="json",
    )

    assert response.status_code == 400
    assert not Generation.objects.exists()
    publish.assert_not_called()


@pytest.mark.parametrize("template_id", [str(uuid4()), "invalid", None])
def test_create_generation_rejects_an_invalid_template(client, publish, template_id):
    response = client.post(
        "/api/generations/",
        {"name": "生成データ", "template_id": template_id, "district_id": "13101"},
        format="json",
    )

    assert response.status_code == 400
    assert not Generation.objects.exists()
    publish.assert_not_called()


def test_create_generation_requires_a_template(client, publish):
    response = client.post(
        "/api/generations/",
        {"name": "生成データ", "district_id": "13101"},
        format="json",
    )

    assert response.status_code == 400
    publish.assert_not_called()


def test_create_generation_records_queue_failure(client, template, publish):
    publish.side_effect = OperationalError("unavailable")

    response = client.post(
        "/api/generations/",
        {"name": "生成データ", "template_id": str(template.id), "prefecture_id": "13"},
        format="json",
    )

    assert response.status_code == 503
    generation = Generation.objects.get()
    assert generation.status == "failed"
    assert generation.failure_reason == "The generation queue is unavailable."
    publish.assert_called_once()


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


def test_invalid_saved_definition_fails_generation_without_entities(template):
    generation = Generation.objects.create(
        name="生成データ", template=template, district_id="13101"
    )

    generate_dataset.run(str(generation.id))
    generation.refresh_from_db()

    assert generation.status == "failed"
    assert generation.failure_reason == "The saved template definition is invalid."
    assert not Entity.objects.exists()


@pytest.mark.parametrize("name", ["  港区 サンプル  ", "a" * 100, "あ" * 80, "😀" * 60])
def test_create_generation_saves_a_trimmed_filename_safe_name(
    client, template, publish, name
):
    response = client.post(
        "/api/generations/",
        {"name": name, "template_id": str(template.id), "district_id": "13101"},
        format="json",
    )

    assert response.status_code == 201
    assert Generation.objects.get().name == name.strip()


@pytest.mark.parametrize("name", ["", "   ", None, 123])
def test_create_generation_rejects_an_empty_or_non_text_name(
    client, template, publish, name
):
    response = client.post(
        "/api/generations/",
        {"name": name, "template_id": str(template.id), "district_id": "13101"},
        format="json",
    )

    assert response.status_code == 400
    assert "name" in response.json()
    assert not Generation.objects.exists()
    publish.assert_not_called()


def test_create_generation_requires_a_name(client, template, publish):
    response = client.post(
        "/api/generations/",
        {"template_id": str(template.id), "district_id": "13101"},
        format="json",
    )

    assert response.status_code == 400
    assert "name" in response.json()
    publish.assert_not_called()


@pytest.mark.parametrize(
    "name",
    [
        "a" * 101,
        "あ" * 81,
        "😀" * 61,
        "a/b",
        "a\\b",
        "a:b",
        "a?b",
        'a"b',
        "a<b",
        "a>b",
        "a|b",
        "a*b",
        "a\nb",
        "a\x00b",
        "a\x85b",
        "name.",
        ".",
        "..",
        "CON",
        "nul.txt",
        "COM1",
        "lpt9.csv",
        "COM¹",
        "CON .csv",
    ],
)
def test_create_generation_rejects_names_that_cannot_be_downloaded_safely(
    client, template, publish, name
):
    response = client.post(
        "/api/generations/",
        {"name": name, "template_id": str(template.id), "district_id": "13101"},
        format="json",
    )

    assert response.status_code == 400
    assert "name" in response.json()
    assert not Generation.objects.exists()
    publish.assert_not_called()


def test_create_generation_allows_reusing_a_name(client, template, publish):
    for _ in range(2):
        response = client.post(
            "/api/generations/",
            {
                "name": "同じ名前",
                "template_id": str(template.id),
                "district_id": "13101",
            },
            format="json",
        )
        assert response.status_code == 201

    assert Generation.objects.filter(name="同じ名前").count() == 2


def test_list_generations_returns_successful_datasets_with_area_and_spatial_files(
    client, template
):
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
        response = client.get("/api/generations/")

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
        response = client.get("/api/generations/")

    assert [result["id"] for result in response.json()] == sorted(str(id) for id in ids)


def test_list_generations_returns_an_empty_list_when_no_datasets_succeeded(client):
    assert client.get("/api/generations/").json() == []


def test_list_generations_remains_available_when_the_area_catalog_is_unavailable(
    client, template
):
    Generation.objects.create(
        name="Sample", template=template, district_id="13101", status="succeeded"
    )

    with patch("pipesets.views.generation.get_generation_areas", side_effect=OSError):
        response = client.get("/api/generations/")

    assert response.status_code == 200
    assert response.json()[0]["area"] is None
    assert response.json()[0]["district_id"] == "13101"
