from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import connection
from kombu.exceptions import OperationalError

from pipesets.models import Entity, Generation

pytestmark = pytest.mark.django_db(transaction=True)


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
