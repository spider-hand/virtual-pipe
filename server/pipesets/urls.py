from django.urls import path

from pipesets.views.district import districts, prefectures
from pipesets.views.pipeset import (
    attribute_sets,
    download_pipeset,
    get_pipeset_status,
    pipesets,
)
from pipesets.views.road import road_data, road_data_setups
from pipesets.views.storage import storage_events
from pipesets.views.template import get_template_status, templates

urlpatterns = [
    path("storage/events/", storage_events, name="storage-events"),
    path("templates/", templates, name="templates"),
    path("templates/<uuid:id>/", get_template_status, name="template-status"),
    path("road-data/", road_data, name="road-data"),
    path("road-data/setups/", road_data_setups, name="road-data-setups"),
    path("attribute-sets/", attribute_sets, name="attribute-sets"),
    path("districts/", districts, name="districts"),
    path("prefectures/", prefectures, name="prefectures"),
    path("pipesets/", pipesets, name="pipesets"),
    path("pipesets/<uuid:id>/", get_pipeset_status, name="pipeset-status"),
    path("pipesets/<uuid:id>/export/", download_pipeset, name="pipeset-export"),
]
