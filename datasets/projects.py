"""Ingestion logic for updating Project details from an uploaded CSV file."""

import csv
from dataclasses import dataclass, field
from io import TextIOWrapper
from typing import Any

from django.db import transaction

from .models import Project

PROJECT_COLUMNS = ("project_id", "title", "rationale", "methods")


class ProjectIngestError(Exception):
    """Raised when a projects CSV file as a whole can't be read."""


@dataclass
class ProjectUploadResult:
    created: int = 0
    updated: int = 0
    # (row number as shown in a spreadsheet, reason) for each skipped row
    skipped: list[tuple[int, str]] = field(default_factory=list)


def update_projects(file: Any) -> ProjectUploadResult:
    """Adds or edits Project rows from a CSV file, keyed on project_id.

    Each row overwrites all of that project's fields, so an empty cell
    clears the existing value. Projects not in the file are left alone.
    Rows with a missing, non-integer or repeated project_id are skipped
    and reported, rather than failing the whole upload.

    Args:
        file: A binary file-like object containing the CSV, with columns
            "project_id", "title", "rationale", "methods".

    Raises:
        ProjectIngestError: if the columns are wrong or there are no rows.
    """

    # csv.DictReader needs a text-mode file; uploaded files arrive as
    # bytes, so wrap and decode. utf-8-sig drops the BOM Excel adds.
    csv_file = TextIOWrapper(file, encoding="utf-8-sig", newline="")

    reader = csv.DictReader(csv_file)

    if reader.fieldnames is None or not set(PROJECT_COLUMNS).issubset(
        reader.fieldnames
    ):
        raise ProjectIngestError(
            f"CSV must have columns {list(PROJECT_COLUMNS)}, got {reader.fieldnames}."
        )

    result = ProjectUploadResult()
    seen_ids: set[int] = set()

    with transaction.atomic():
        # Row 1 is the header, so data starts at row 2.
        for row_number, row in enumerate(reader, start=2):
            raw_id = (row.get("project_id") or "").strip()
            try:
                project_id = int(raw_id)
            except ValueError:
                result.skipped.append(
                    (row_number, f"project_id {raw_id!r} is not an integer")
                )
                continue

            if project_id in seen_ids:
                result.skipped.append(
                    (row_number, f"project_id {project_id} appears more than once")
                )
                continue
            seen_ids.add(project_id)

            _, created = Project.objects.update_or_create(
                id=project_id,
                defaults={
                    "title": (row.get("title") or "").strip(),
                    "rationale": (row.get("rationale") or "").strip(),
                    "methods": (row.get("methods") or "").strip(),
                },
            )
            if created:
                result.created += 1
            else:
                result.updated += 1

        if not seen_ids and not result.skipped:
            raise ProjectIngestError("CSV file contains no data rows.")

    return result
