import pytest
from rest_framework.test import APIClient

from pipesets.models import Template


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
