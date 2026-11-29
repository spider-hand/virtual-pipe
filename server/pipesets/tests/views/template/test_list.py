from uuid import UUID

import pytest
from django.urls import reverse

from pipesets.models import Template

pytestmark = pytest.mark.django_db


def test_list_templates_returns_all_states_and_saved_definitions(client):
    definition = {
        "files": [
            {
                "filename": "管路.csv",
                "format": "csv",
                "source_row_count": 1001,
                "columns": [{"name": "id"}, {"name": "material"}],
            },
            {"filename": "設備.parquet", "columns": [{"name": "pipe_id"}]},
        ]
    }
    expected = []
    for status in Template.Status.values:
        template = Template.objects.create(
            name=status,
            status=status,
            file_count=2,
            definition=definition if status == Template.Status.SUCCEEDED else None,
            analysis_metadata={"model": "test-model", "response_id": "test-response"},
        )
        expected.append(
            {
                "id": str(template.id),
                "name": status,
                "status": status,
                "file_count": 2,
                "definition": template.definition,
            }
        )

    response = client.get(reverse("templates"))

    assert response.status_code == 200
    assert response.json() == sorted(expected, key=lambda template: template["name"])


def test_list_templates_orders_equal_names_by_id(client):
    for id in [3, 2, 1]:
        Template.objects.create(
            id=UUID(int=id), name="Services" if id == 3 else "Mains", file_count=1
        )

    response = client.get(reverse("templates"))

    assert response.status_code == 200
    assert [template["id"] for template in response.json()] == [
        str(UUID(int=id)) for id in [1, 2, 3]
    ]


@pytest.mark.parametrize("status", Template.Status.values)
def test_list_templates_filters_by_status(client, status):
    templates = {
        state: Template.objects.create(name="Mains", status=state, file_count=1)
        for state in Template.Status.values
    }

    response = client.get(reverse("templates"), {"status": status})

    assert response.status_code == 200
    assert [template["id"] for template in response.json()] == [
        str(templates[status].id)
    ]


@pytest.mark.parametrize("query", [{}, {"status": "succeeded"}])
def test_list_templates_returns_an_empty_array_when_none_match(client, query):
    if query:
        Template.objects.create(name="Mains", file_count=1)

    response = client.get(reverse("templates"), query)

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    "status",
    ["", "invalid", "SUCCEEDED", ["succeeded", "failed"], ["failed", "failed"]],
)
def test_list_templates_rejects_invalid_or_repeated_status(client, status):
    response = client.get(reverse("templates"), {"status": status})

    assert response.status_code == 400
    assert "status" in response.json()


@pytest.mark.parametrize("failure_reason", ["", "The sample file is malformed."])
def test_list_templates_includes_only_nonempty_failure_reasons(client, failure_reason):
    Template.objects.create(
        name="Mains",
        file_count=1,
        status=Template.Status.FAILED,
        failure_reason=failure_reason,
    )

    response = client.get(reverse("templates"))

    assert response.status_code == 200
    template = response.json()[0]
    if failure_reason:
        assert template["failure_reason"] == failure_reason
    else:
        assert "failure_reason" not in template
