from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlparse

import pytest
from botocore.exceptions import NoCredentialsError
from django.urls import reverse
from rest_framework.test import APIClient

from pipesets.models import Template

pytestmark = pytest.mark.django_db

MISSING = object()


@pytest.fixture
def client():
    return APIClient()


@pytest.mark.parametrize(
    "filenames",
    [
        pytest.param(
            ["管路.csv", "設備.parquet"], id="mixed-supported-formats-are-accepted"
        ),
        pytest.param(
            [f"sample-{index}.CSV" for index in range(20)],
            id="maximum-file-count-and-uppercase-extension-are-accepted",
        ),
    ],
)
def test_create_template_returns_upload_urls_under_its_id(client, filenames, settings):
    # Record upload signing and provide the selected supported filenames.
    settings.STORAGE_PUBLIC_ENDPOINT = "http://localhost:9000"

    # Submit the template creation request.
    response = client.post(
        reverse("templates"),
        {"name": " 配水管 ", "filenames": filenames},
        format="json",
    )

    # Verify: The created template owns the signed upload paths for all requested files.
    assert response.status_code == 201
    template = Template.objects.get(pk=response.data["id"])
    assert template.name == response.data["name"] == "配水管"
    assert template.status == "uploading"
    assert template.file_count == len(filenames)
    assert response.data["status"] == "uploading"
    assert response.data["file_count"] == len(filenames)
    assert response.data["expires_in"] == 900

    for upload, filename in zip(response.data["uploads"], filenames, strict=True):
        assert upload["filename"] == filename
        url = urlparse(upload["url"])
        assert url.netloc == "localhost:9000"
        assert unquote(url.path) == f"/template-samples/{template.id}/{filename}"
        query = parse_qs(url.query)
        assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
        assert query["X-Amz-Expires"] == ["900"]
        assert "X-Amz-Signature" in query


@pytest.mark.parametrize(
    "invalid_values, error_field",
    [
        pytest.param({"filenames": []}, "filenames", id="empty-file-list-is-rejected"),
        pytest.param(
            {"filenames": ["sample.csv"] * 2},
            "filenames",
            id="duplicate-filenames-are-rejected",
        ),
        pytest.param(
            {"filenames": [f"{index}.csv" for index in range(21)]},
            "filenames",
            id="file-count-limit-is-enforced",
        ),
        pytest.param(
            {"filenames": ["../sample.csv"]}, "filenames", id="parent-path-is-rejected"
        ),
        pytest.param(
            {"filenames": ["folder/sample.csv"]},
            "filenames",
            id="nested-path-is-rejected",
        ),
        pytest.param(
            {"filenames": ["folder\\sample.csv"]},
            "filenames",
            id="backslash-path-is-rejected",
        ),
        pytest.param(
            {"filenames": ["sample\n.csv"]},
            "filenames",
            id="newline-in-filename-is-rejected",
        ),
        pytest.param(
            {"filenames": ["sample\x00.csv"]},
            "filenames",
            id="null-byte-in-filename-is-rejected",
        ),
        pytest.param(
            {"filenames": ["sample.json"]},
            "filenames",
            id="unsupported-format-is-rejected",
        ),
        pytest.param({"filenames": [""]}, "filenames", id="empty-filename-is-rejected"),
        pytest.param(
            {"filenames": [123]}, "filenames", id="nonstring-filename-is-rejected"
        ),
        pytest.param(
            {"filenames": ["x" * 252 + ".csv"]},
            "filenames",
            id="filename-length-limit-is-enforced",
        ),
        pytest.param(
            {"filenames": MISSING}, "filenames", id="missing-filenames-is-rejected"
        ),
        pytest.param({"name": ""}, "name", id="empty-name-is-rejected"),
        pytest.param({"name": "   "}, "name", id="whitespace-name-is-rejected"),
        pytest.param({"name": "x" * 256}, "name", id="name-length-limit-is-enforced"),
        pytest.param({"name": None}, "name", id="null-name-is-rejected"),
        pytest.param({"name": 123}, "name", id="nonstring-name-is-rejected"),
        pytest.param({"name": MISSING}, "name", id="missing-name-is-rejected"),
    ],
)
def test_create_template_rejects_invalid_requests(client, invalid_values, error_field):
    # Replace or omit the selected field in an otherwise valid creation request.
    payload = {"name": "配水管", "filenames": ["sample.csv"], **invalid_values}
    payload = {key: value for key, value in payload.items() if value is not MISSING}

    # Submit the template creation request.
    response = client.post(reverse("templates"), payload, format="json")

    # Verify: The request returns 400 for the affected field without creating a template or signing uploads.
    assert response.status_code == 400
    assert error_field in response.json()
    assert not Template.objects.exists()


def test_create_template_does_not_save_a_record_when_signing_fails(client):
    # Make upload URL signing fail.
    with patch(
        "pipesets.views.template.storage_client", side_effect=NoCredentialsError
    ):
        # Submit the template creation request.
        response = client.post(
            reverse("templates"),
            {"name": "配水管", "filenames": ["sample.csv"]},
            format="json",
        )

    # Verify: The signing failure returns 503 without persisting a template.
    assert response.status_code == 503
    assert not Template.objects.exists()
