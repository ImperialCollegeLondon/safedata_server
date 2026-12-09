from django.urls import path
from django.views.generic import RedirectView

from datasets.views import (
    dataset_detail,
    dataset_list,
    project_detail,
    project_list,
    taxa_browse,
)

app_name = "datasets"

urlpatterns = [
    path("", dataset_list, name="list"),
    # Old upload page, now part of the combined upload page.
    path("upload/", RedirectView.as_view(pattern_name="api:upload")),
    path("taxa/", taxa_browse, name="taxa"),
    path("projects/", project_list, name="project_list"),
    path("projects/<int:project_id>/", project_detail, name="project_detail"),
    path("<int:zenodo_record_id>/", dataset_detail, name="detail"),
]
