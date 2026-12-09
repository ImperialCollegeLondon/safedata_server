import django_tables2 as tables
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.html import format_html

from .models import Dataset, Project


def dataset_list(request):
    """Searchable list of datasets. Shows only the latest version of each
    dataset by default (per zenodo_concept_id) - older versions remain
    reachable via the detail page of a search result, but aren't
    surfaced in the list itself.
    """
    query = request.GET.get("q", "").strip()

    datasets = Dataset.latest_versions().order_by("-zenodo_publication_date")

    if query:
        filters = (
            Q(title__icontains=query)
            | Q(description__icontains=query)
            | Q(keywords__keyword__icontains=query)
            | Q(authors__name__icontains=query)
            | Q(projects__title__icontains=query)
        )
        # A bare number may be a project id.
        if query.isdigit():
            filters |= Q(projects__id=int(query))
        datasets = datasets.filter(filters).distinct()

    context = {
        "datasets": datasets,
        "query": query,
    }
    return render(request, "datasets/list.html", context)


class VersionsTable(tables.Table):
    def __init__(self, *args, **kwargs):
        self.highlight_id = kwargs.pop("highlight_id", None)
        super().__init__(*args, **kwargs)

    def get_row_class(self, record):
        if self.highlight_id and record.zenodo_record_id == int(self.highlight_id):
            return "current-row"
        return ""

    class Meta:
        model = Dataset
        sequence = (
            "zenodo_record_id",
            "zenodo_publication_date",
            "access",
            "zenodo_record_doi",
        )
        exclude = (
            "id",
            "zenodo_concept_id",
            "zenodo_concept_doi",
            "title",
            "description",
            "embargo_date",
            "access_conditions",
            "validator_version",
            "gbif_timestamp",
            "temporal_extent_start",
            "temporal_extent_end",
            "latitudinal_extent_min",
            "latitudinal_extent_max",
            "longitudinal_extent_min",
            "longitudinal_extent_max",
        )
        orderable = False
        row_attrs = {"class": lambda table, record: table.get_row_class(record)}  # noqa: RUF012

    def render_zenodo_record_doi(self, record):
        """Render Zenodo links."""
        return format_html(
            '<a href="https://zenodo.org/records/{}">{}</a>',
            record.zenodo_record_id,
            record.zenodo_record_doi,
        )

    def render_zenodo_record_id(self, record):
        """Render internal links to dataset details."""

        return format_html(
            '<a href="{}">{}</a>',
            reverse("datasets:detail", args=[record.zenodo_record_id]),
            record.zenodo_record_id,
        )


def dataset_detail(request, zenodo_record_id):
    """Full metadata for one dataset."""
    dataset = get_object_or_404(
        Dataset.objects.prefetch_related(
            "authors",
            "funders",
            "permits",
            "keywords",
            "worksheets__fields",
            "projects",
            "files",
        ),
        zenodo_record_id=zenodo_record_id,
    )

    taxa_gbif_count = dataset.taxa.filter(source="gbif").count()
    taxa_sequence_count = dataset.taxa.filter(source="sequence").count()
    locations_resolved_count = dataset.locations.filter(
        gazetteer_location__isnull=False
    ).count()

    versions = Dataset.objects.filter(
        zenodo_concept_id=dataset.zenodo_concept_id
    ).order_by("-zenodo_publication_date")

    context = {
        "dataset": dataset,
        "taxa_gbif_count": taxa_gbif_count,
        "taxa_sequence_count": taxa_sequence_count,
        "locations_total_count": dataset.locations.count(),
        "locations_resolved_count": locations_resolved_count,
        "versions": VersionsTable(versions, highlight_id=dataset.zenodo_record_id),
    }
    return render(request, "datasets/detail.html", context)


def taxa_browse(request):
    """Browse the global taxon coverage across all datasets - GBIF and
    sequence-derived taxa shown separately (per taxon_coverage endpoints),
    since the two can't be meaningfully combined."""
    return render(request, "datasets/taxa.html")


def project_list(request):
    """Searchable list of projects, with the number of datasets in each.

    Dataset counts only include the latest version of each dataset, to
    match the dataset list.
    """
    query = request.GET.get("q", "").strip()

    latest_ids = Dataset.latest_versions().values("id")
    projects = Project.objects.annotate(
        dataset_count=Count("datasets", filter=Q(datasets__id__in=latest_ids))
    ).order_by("id")

    if query:
        filters = (
            Q(title__icontains=query)
            | Q(rationale__icontains=query)
            | Q(methods__icontains=query)
        )
        # A bare number may be a project id.
        if query.isdigit():
            filters |= Q(id=int(query))
        projects = projects.filter(filters)

    context = {
        "projects": projects,
        "query": query,
    }
    return render(request, "datasets/project_list.html", context)


def project_detail(request, project_id):
    """One project's details and the latest version of each of its datasets."""
    project = get_object_or_404(Project, id=project_id)

    datasets = (
        Dataset.latest_versions()
        .filter(projects=project)
        .order_by("-zenodo_publication_date")
    )

    context = {
        "project": project,
        "datasets": datasets,
    }
    return render(request, "datasets/project_detail.html", context)
