import csv
import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from datasets.helpers import _dataset_upload
from datasets.ingest import DatasetIngestError
from datasets.projects import ProjectIngestError, update_projects
from gazetteer.ingest import (
    GazetteerAliasIngestError,
    GazetteerIngestError,
    update_gazetteer,
    update_gazetteer_aliases,
)


def home(request):
    return render(request, "home.html")


@login_required
def upload_page(request):
    """A single browser-based upload page for the gazetteer, location
    aliases, datasets and projects, alongside the existing
    token-authenticated API endpoints."""
    if request.method == "POST":
        handler = _UPLOAD_HANDLERS.get(request.POST.get("upload_type"))
        uploaded_file = request.FILES.get("file")

        if handler is None:
            messages.error(request, "Unknown upload type.")
        elif uploaded_file is None:
            messages.error(request, "No file was provided.")
        else:
            handler(request, uploaded_file)

        return redirect("upload")

    return render(request, "upload.html")


def _handle_gazetteer_upload(request, uploaded_file):
    try:
        update_gazetteer(uploaded_file)
    except (json.JSONDecodeError, GazetteerIngestError) as exc:
        messages.error(request, f"Gazetteer upload failed: {exc}")
        return

    messages.success(request, "Gazetteer uploaded successfully.")


def _handle_aliases_upload(request, uploaded_file):
    try:
        update_gazetteer_aliases(uploaded_file.file)
    except (UnicodeDecodeError, GazetteerAliasIngestError) as exc:
        messages.error(request, f"Aliases upload failed: {exc}")
        return

    messages.success(request, "Aliases uploaded successfully.")


def _handle_dataset_upload(request, uploaded_file):
    try:
        dataset = _dataset_upload(uploaded_file)
    except (json.JSONDecodeError, DatasetIngestError) as exc:
        messages.error(request, f"Dataset upload failed: {exc}")
        return

    messages.success(request, f'Dataset "{dataset.title}" uploaded successfully.')


def _handle_projects_upload(request, uploaded_file):
    try:
        result = update_projects(uploaded_file.file)
    except (UnicodeDecodeError, csv.Error, ProjectIngestError) as exc:
        messages.error(request, f"Projects upload failed: {exc}")
        return

    messages.success(
        request,
        f"Projects uploaded: {result.created} created, {result.updated} updated.",
    )
    for row, reason in result.skipped:
        messages.warning(request, f"Skipped row {row}: {reason}")


_UPLOAD_HANDLERS = {
    "gazetteer": _handle_gazetteer_upload,
    "aliases": _handle_aliases_upload,
    "dataset": _handle_dataset_upload,
    "projects": _handle_projects_upload,
}
