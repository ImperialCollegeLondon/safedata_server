from django.urls import path
from django.views.generic import RedirectView

from datasets.views import (
    dataset_detail,
    dataset_list,
    taxa_browse,
)

app_name = "datasets"

urlpatterns = [
    path("", dataset_list, name="list"),
    # Old upload page, now part of the combined upload page.
    path("upload/", RedirectView.as_view(pattern_name="api:upload")),
    path("taxa/", taxa_browse, name="taxa"),
    path("<int:zenodo_record_id>/", dataset_detail, name="detail"),
]
