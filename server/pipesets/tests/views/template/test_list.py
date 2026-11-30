from uuid import UUID

import pytest
from django.urls import reverse

from pipesets.models import Template

pytestmark = pytest.mark.django_db


def test_list_templates_returns_all_states_and_saved_definitions(client):
    # Create templates in every state, with a saved definition only after successful analysis.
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

    # Request the template list.
    response = client.get(reverse("templates"))

    # Verify: All templates are returned in name order with their saved definitions and public fields.
    assert response.status_code == 200
    assert response.json() == sorted(expected, key=lambda template: template["name"])


def test_list_templates_orders_equal_names_by_id(client):
    # Create templates whose names tie and whose IDs distinguish their order.
    for id in [3, 2, 1]:
        Template.objects.create(
            id=UUID(int=id), name="Services" if id == 3 else "Mains", file_count=1
        )

    # Request the template list.
    response = client.get(reverse("templates"))

    # Verify: Templates are ordered by name, with tied names ordered by ID.
    assert response.status_code == 200
    assert [template["id"] for template in response.json()] == [
        str(UUID(int=id)) for id in [1, 2, 3]
    ]


@pytest.mark.parametrize(
    "status",
    [
        pytest.param("uploading", id="uploading-filter-is-supported"),
        pytest.param("queued", id="queued-filter-is-supported"),
        pytest.param("analyzing", id="analyzing-filter-is-supported"),
        pytest.param("succeeded", id="succeeded-filter-is-supported"),
        pytest.param("failed", id="failed-filter-is-supported"),
    ],
)
def test_list_templates_filters_by_status(client, status):
    # Create one template in every supported state.
    templates = {
        state: Template.objects.create(name="Mains", status=state, file_count=1)
        for state in Template.Status.values
    }

    # Request the template list.
    response = client.get(reverse("templates"), {"status": status})

    # Verify: Only the template in the requested state is returned.
    assert response.status_code == 200
    assert [template["id"] for template in response.json()] == [
        str(templates[status].id)
    ]


@pytest.mark.parametrize(
    "query",
    [
        pytest.param({}, id="empty-database-returns-empty-list"),
        pytest.param({"status": "succeeded"}, id="unmatched-filter-returns-empty-list"),
    ],
)
def test_list_templates_returns_an_empty_array_when_none_match(client, query):
    # Leave the database empty or create a template excluded by the requested filter.
    if query:
        Template.objects.create(name="Mains", file_count=1)

    # Request the template list.
    response = client.get(reverse("templates"), query)

    # Verify: The request succeeds with an empty array.
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    "status",
    [
        pytest.param("", id="empty-status-is-rejected"),
        pytest.param("invalid", id="unknown-status-is-rejected"),
        pytest.param("SUCCEEDED", id="status-is-case-sensitive"),
        pytest.param(["succeeded", "failed"], id="mixed-statuses-are-rejected"),
        pytest.param(["failed", "failed"], id="repeated-status-is-rejected"),
    ],
)
def test_list_templates_rejects_invalid_or_repeated_status(client, status):
    # Request the template list.
    response = client.get(reverse("templates"), {"status": status})

    # Verify: The request returns 400 with a status validation error.
    assert response.status_code == 400
    assert "status" in response.json()


@pytest.mark.parametrize(
    "failure_reason",
    [
        pytest.param("", id="empty-failure-reason-is-omitted"),
        pytest.param(
            "The sample file is malformed.", id="nonempty-failure-reason-is-included"
        ),
    ],
)
def test_list_templates_includes_only_nonempty_failure_reasons(client, failure_reason):
    # Create a failed template with the selected failure reason.
    Template.objects.create(
        name="Mains",
        file_count=1,
        status=Template.Status.FAILED,
        failure_reason=failure_reason,
    )

    # Request the template list.
    response = client.get(reverse("templates"))

    # Verify: The response includes the failure reason only when it is nonempty.
    assert response.status_code == 200
    template = response.json()[0]
    if failure_reason:
        assert template["failure_reason"] == failure_reason
    else:
        assert "failure_reason" not in template
