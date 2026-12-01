"""Gazetteer app URLs."""

from django.urls import path
from django.views.generic import RedirectView

from gazetteer.views import gazetteer_map

app_name = "gazetteer"

urlpatterns = [
    path("map/", gazetteer_map, name="map"),
    # Old upload page, now part of the combined upload page.
    path("upload/", RedirectView.as_view(pattern_name="api:upload")),
]
