from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlparse

import pytest
from botocore.exceptions import NoCredentialsError
from django.urls import reverse
from rest_framework.test import APIClient

from pipesets.models import Template

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return APIClient()


@pytest.mark.parametrize(
    "filenames",
    [
        ["管路.csv", "設備.parquet"],
        [f"sample-{index}.CSV" for index in range(20)],
    ],
)
def test_create_template_returns_upload_urls_under_its_id(client, filenames, settings):
    settings.STORAGE_PUBLIC_ENDPOINT = "http://localhost:9000"

    response = client.post(
        reverse("templates"),
        {"name": " 配水管 ", "filenames": filenames},
        format="json",
    )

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
    "filenames",
    [
        [],
        ["sample.csv"] * 2,
        [f"{index}.csv" for index in range(21)],
        ["../sample.csv"],
        ["folder/sample.csv"],
        ["folder\\sample.csv"],
        ["sample\n.csv"],
        ["sample\x00.csv"],
        ["sample.json"],
        [""],
        [123],
        ["x" * 252 + ".csv"],
    ],
)
def test_create_template_rejects_invalid_filenames(client, filenames):
    response = client.post(
        reverse("templates"),
        {"name": " 配水管 ", "filenames": filenames},
        format="json",
    )

    assert response.status_code == 400
    assert not Template.objects.exists()


def test_create_template_requires_filenames(client):
    response = client.post(reverse("templates"), {"name": "配水管"}, format="json")

    assert response.status_code == 400
    assert not Template.objects.exists()


def test_create_template_does_not_save_a_record_when_signing_fails(client):
    with patch(
        "pipesets.views.template.storage_client", side_effect=NoCredentialsError
    ):
        response = client.post(
            reverse("templates"),
            {"name": "配水管", "filenames": ["sample.csv"]},
            format="json",
        )

    assert response.status_code == 503
    assert not Template.objects.exists()


@pytest.mark.parametrize("name", ["", "   ", "x" * 256, None, 123])
def test_create_template_rejects_invalid_names(client, name):
    response = client.post(
        reverse("templates"), {"name": name, "filenames": ["sample.csv"]}, format="json"
    )

    assert response.status_code == 400
    assert not Template.objects.exists()


def test_create_template_requires_a_name(client):
    response = client.post(
        reverse("templates"), {"filenames": ["sample.csv"]}, format="json"
    )

    assert response.status_code == 400
    assert not Template.objects.exists()
