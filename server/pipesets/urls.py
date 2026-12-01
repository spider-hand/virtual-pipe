from django.urls import path

from pipesets.views.district import districts, prefectures
from pipesets.views.generation import (
    export_generation,
    generations,
    get_generation_preview,
    get_generation_status,
)
from pipesets.views.road import road_data, road_data_setups
from pipesets.views.storage import storage_events
from pipesets.views.template import get_template_status, templates

urlpatterns = [
    path("generations/", generations, name="generations"),
    path("generations/<uuid:id>/", get_generation_status, name="generation-status"),
    path("generations/<uuid:id>/export/", export_generation, name="generation-export"),
    path(
        "generations/<uuid:id>/preview/",
        get_generation_preview,
        name="generation-preview",
    ),
    path("storage/events/", storage_events, name="storage-events"),
    path("templates/", templates, name="templates"),
    path("templates/<uuid:id>/", get_template_status, name="template-status"),
    path("road-data/", road_data, name="road-data"),
    path("road-data/setups/", road_data_setups, name="road-data-setups"),
    path("districts/", districts, name="districts"),
    path("prefectures/", prefectures, name="prefectures"),
]
