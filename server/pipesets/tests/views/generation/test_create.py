from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import connection
from kombu.exceptions import OperationalError

from pipesets.models import Entity, Generation

pytestmark = pytest.mark.django_db(transaction=True)

MISSING = object()


@pytest.fixture
def publish():
    with patch("pipesets.views.generation.generate_dataset.apply_async") as publish:
        yield publish


@pytest.mark.parametrize(
    "area",
    [
        pytest.param({"district_id": "01101"}, id="district-selection-is-queued"),
        pytest.param({"prefecture_id": "01"}, id="prefecture-selection-is-queued"),
    ],
)
def test_create_generation_queues_the_selected_template_and_area_after_commit(
    client, template, publish, area
):
    # Observe the committed generation state when the worker job is published.
    def verify_committed(*, args, retry):
        assert not connection.in_atomic_block
        generation = Generation.objects.get(pk=args[0])
        assert generation.name == "生成データ"
        assert generation.template == template
        assert generation.status == "queued"
        assert retry is False

    publish.side_effect = verify_committed

    # Submit the generation creation request.
    response = client.post(
        "/api/generations/",
        {"name": "生成データ", "template_id": str(template.id), **area},
        format="json",
    )

    # Verify: The generation is queued for the selected area after commit without creating entities yet.
    assert response.status_code == 201
    generation = Generation.objects.get()
    assert response.json() == {"id": str(generation.id), "status": "queued"}
    assert generation.district_id == area.get("district_id", "")
    assert generation.prefecture_id == area.get("prefecture_id", "")
    assert not Entity.objects.exists()
    publish.assert_called_once_with(args=[str(generation.id)], retry=False)


@pytest.mark.parametrize(
    "invalid_values, error_field",
    [
        pytest.param(
            {"district_id": "13101", "prefecture_id": "13"},
            "non_field_errors",
            id="conflicting-areas-are-rejected",
        ),
        pytest.param(
            {"district_id": "1234"}, "district_id", id="short-district-code-is-rejected"
        ),
        pytest.param(
            {"district_id": "１２３４５"},
            "district_id",
            id="fullwidth-district-code-is-rejected",
        ),
        pytest.param(
            {"district_id": "abcde"},
            "district_id",
            id="alphabetic-district-code-is-rejected",
        ),
        pytest.param(
            {"district_id": "13101\n"},
            "district_id",
            id="trailing-newline-in-district-is-rejected",
        ),
        pytest.param(
            {"district_id": 13101},
            "district_id",
            id="numeric-district-code-is-rejected",
        ),
        pytest.param(
            {"district_id": MISSING, "prefecture_id": "1"},
            "prefecture_id",
            id="short-prefecture-code-is-rejected",
        ),
        pytest.param(
            {"district_id": MISSING, "prefecture_id": "123"},
            "prefecture_id",
            id="long-prefecture-code-is-rejected",
        ),
        pytest.param(
            {"district_id": MISSING, "prefecture_id": None},
            "prefecture_id",
            id="null-prefecture-code-is-rejected",
        ),
        pytest.param(
            {"district_id": MISSING}, "non_field_errors", id="missing-area-is-rejected"
        ),
        pytest.param(
            {"district_id": "", "prefecture_id": ""},
            "non_field_errors",
            id="empty-area-is-rejected",
        ),
        pytest.param(
            {"template_id": str(uuid4())},
            "template_id",
            id="missing-template-is-rejected",
        ),
        pytest.param(
            {"template_id": "invalid"},
            "template_id",
            id="malformed-template-id-is-rejected",
        ),
        pytest.param(
            {"template_id": None}, "template_id", id="null-template-id-is-rejected"
        ),
        pytest.param(
            {"template_id": MISSING},
            "template_id",
            id="omitted-template-id-is-rejected",
        ),
        pytest.param({"name": ""}, "name", id="empty-name-is-rejected"),
        pytest.param({"name": "   "}, "name", id="whitespace-name-is-rejected"),
        pytest.param({"name": None}, "name", id="null-name-is-rejected"),
        pytest.param({"name": 123}, "name", id="nonstring-name-is-rejected"),
        pytest.param(
            {"name": "a" * 101}, "name", id="ascii-character-limit-is-enforced"
        ),
        pytest.param(
            {"name": "あ" * 81}, "name", id="japanese-name-byte-limit-is-enforced"
        ),
        pytest.param(
            {"name": "😀" * 61}, "name", id="emoji-name-byte-limit-is-enforced"
        ),
        pytest.param(
            {"name": "a/b"}, "name", id="forbidden-path-character-is-rejected"
        ),
        pytest.param({"name": "a\nb"}, "name", id="control-character-is-rejected"),
        pytest.param(
            {"name": "a\x85b"}, "name", id="unicode-control-character-is-rejected"
        ),
        pytest.param({"name": "name."}, "name", id="trailing-dot-is-rejected"),
        pytest.param({"name": "."}, "name", id="dot-directory-is-rejected"),
        pytest.param({"name": ".."}, "name", id="parent-directory-is-rejected"),
        pytest.param({"name": "CON"}, "name", id="reserved-device-name-is-rejected"),
        pytest.param(
            {"name": "nul.txt"}, "name", id="reserved-device-extension-is-rejected"
        ),
        pytest.param({"name": "COM1"}, "name", id="reserved-port-name-is-rejected"),
        pytest.param(
            {"name": "lpt9.csv"}, "name", id="reserved-port-with-extension-is-rejected"
        ),
        pytest.param(
            {"name": "COM¹"}, "name", id="superscript-device-number-is-rejected"
        ),
        pytest.param(
            {"name": "CON .csv"}, "name", id="spaced-device-extension-is-rejected"
        ),
        pytest.param({"name": MISSING}, "name", id="missing-name-is-rejected"),
    ],
)
def test_create_generation_rejects_invalid_requests(
    client, template, publish, invalid_values, error_field
):
    # Replace or omit the selected field in an otherwise valid generation request.
    payload = {
        "name": "生成データ",
        "template_id": str(template.id),
        "district_id": "13101",
        **invalid_values,
    }
    payload = {key: value for key, value in payload.items() if value is not MISSING}

    # Submit the generation creation request.
    response = client.post("/api/generations/", payload, format="json")

    # Verify: The request returns 400 for the affected field without saving or publishing a generation.
    assert response.status_code == 400
    assert error_field in response.json()
    assert not Generation.objects.exists()
    publish.assert_not_called()


@pytest.mark.parametrize(
    "status",
    [
        pytest.param("uploading", id="uploading-template-is-rejected"),
        pytest.param("queued", id="queued-template-is-rejected"),
        pytest.param("analyzing", id="analyzing-template-is-rejected"),
        pytest.param("failed", id="failed-template-is-rejected"),
    ],
)
def test_create_generation_requires_a_successfully_analyzed_template(
    client, template, publish, status
):
    # Move the template into the selected unfinished or failed analysis state.
    template.status = status
    template.save()

    # Submit the generation creation request.
    response = client.post(
        "/api/generations/",
        {"name": "生成データ", "template_id": str(template.id), "district_id": "13101"},
        format="json",
    )

    # Verify: The request returns 400 without saving or publishing a generation.
    assert response.status_code == 400
    assert not Generation.objects.exists()
    publish.assert_not_called()


@pytest.mark.parametrize(
    "definition",
    [
        pytest.param(None, id="null-definition-is-rejected"),
        pytest.param({}, id="empty-definition-is-rejected"),
    ],
)
def test_create_generation_requires_a_saved_definition(
    client, template, publish, definition
):
    # Remove the usable saved template definition.
    template.definition = definition
    template.save()

    # Submit the generation creation request.
    response = client.post(
        "/api/generations/",
        {"name": "生成データ", "template_id": str(template.id), "district_id": "13101"},
        format="json",
    )

    # Verify: The request returns 400 without saving or publishing a generation.
    assert response.status_code == 400
    assert not Generation.objects.exists()
    publish.assert_not_called()


def test_create_generation_records_queue_failure(client, template, publish):
    # Make publishing the generation job fail.
    publish.side_effect = OperationalError("unavailable")

    # Submit the generation creation request.
    response = client.post(
        "/api/generations/",
        {"name": "生成データ", "template_id": str(template.id), "prefecture_id": "13"},
        format="json",
    )

    # Verify: The request returns 503 and the saved generation records the queue failure.
    assert response.status_code == 503
    generation = Generation.objects.get()
    assert generation.status == "failed"
    assert generation.failure_reason == "The generation queue is unavailable."
    publish.assert_called_once()


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("  港区 サンプル  ", id="surrounding-whitespace-is-trimmed"),
        pytest.param("a" * 100, id="ascii-character-boundary-is-accepted"),
        pytest.param("あ" * 80, id="japanese-byte-boundary-is-accepted"),
        pytest.param("😀" * 60, id="emoji-byte-boundary-is-accepted"),
    ],
)
def test_create_generation_saves_a_trimmed_filename_safe_name(
    client, template, publish, name
):
    # Submit the generation creation request with the selected valid name and the analyzed template.
    response = client.post(
        "/api/generations/",
        {"name": name, "template_id": str(template.id), "district_id": "13101"},
        format="json",
    )

    # Verify: The request succeeds and saves the name without surrounding whitespace.
    assert response.status_code == 201
    assert Generation.objects.get().name == name.strip()
