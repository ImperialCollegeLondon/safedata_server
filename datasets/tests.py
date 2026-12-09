"""Tests for datasets.ingest: creating, updating, and validating datasets
from safedata_validator JSON exports."""

import json
from hashlib import md5
from io import BytesIO, StringIO

import pytest
from django.contrib.gis.geos import Point
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse

from gazetteer.models import Gazetteer, GazetteerAlias

from .ingest import DatasetIngestError, ingest_dataset
from .models import Dataset, DatasetFields, Project, Taxa
from .projects import ProjectIngestError, update_projects


def base_dataset_json(**overrides):
    """A minimal valid dataset export, with every field this app actually
    requires. Individual tests override specific keys to test variations."""
    data = {
        "zenodo": {
            "id": 1000001,
            "conceptrecid": 1000001,
            "doi": "10.5281/zenodo.1000001",
            "conceptdoi": "10.5281/zenodo.1000001",
            "metadata": {"publication_date": "2024-01-15"},
            "files": [
                {
                    "filename": "base_dataset.xlsx",
                    "id": "60f65351-50da-49ae-9aca-f307d650b39b",
                    "filesize": 0,
                    "checksum": "abcdef12345617890",
                    "links": {
                        "download": "https://zenodo.org/api/records/3490675/files/60f65351-50da-49ae-9aca-f307d650b39b"
                    },
                }
            ],
        },
        "title": "Test Dataset",
        "description": "A dataset for testing.",
        "access": "Open",
        "embargo_date": None,
        "access_conditions": None,
        "validator_version": "3.1.1",
        "gbif_timestamp": None,
        "project_ids": [],
        "authors": [],
        "funders": [],
        "permits": [],
        "keywords": [],
        "dataworksheets": [],
        "gbif_taxa": [],
        "sequenced_taxa": {},
        "locations": [],
        "temporal_extent": None,
        "latitudinal_extent": None,
        "longitudinal_extent": None,
    }
    data.update(overrides)
    return data


class TestIngestDatasetCore:
    def test_creates_dataset_with_correct_fields(self, db):
        data = base_dataset_json(
            title="Real Title",
            temporal_extent=["2014-10-01", "2018-09-01"],
            latitudinal_extent=[4.64, 4.95],
            longitudinal_extent=[116.95, 117.79],
        )

        dataset = ingest_dataset(data)

        assert dataset.title == "Real Title"
        assert dataset.zenodo_record_id == 1000001
        assert dataset.temporal_extent_start.isoformat() == "2014-10-01"
        assert dataset.temporal_extent_end.isoformat() == "2018-09-01"
        assert dataset.latitudinal_extent_min == 4.64
        assert dataset.longitudinal_extent_max == 117.79

    def test_missing_zenodo_record_id_raises(self, db):
        data = base_dataset_json()
        del data["zenodo"]["id"]

        with pytest.raises(DatasetIngestError):
            ingest_dataset(data)

    def test_missing_title_raises(self, db):
        data = base_dataset_json()
        del data["title"]

        with pytest.raises(DatasetIngestError):
            ingest_dataset(data)

    def test_invalid_date_raises(self, db):
        data = base_dataset_json(embargo_date="not-a-date")

        with pytest.raises(DatasetIngestError):
            ingest_dataset(data)

    def test_missing_dataset_fails_atomically(self, db):
        """A failure partway through ingestion should roll back the whole
        thing - no orphaned Dataset row left behind."""
        data = base_dataset_json(
            locations=[
                {
                    "name": "Nonexistent Location",
                    "new_location": False,
                    "wkt_wgs84": "NOT WKT",
                }
            ]
        )

        with pytest.raises(DatasetIngestError):
            ingest_dataset(data)

        assert Dataset.objects.count() == 0


class TestIngestDatasetVersioning:
    def test_reingesting_same_zenodo_record_id_updates_in_place(self, db):
        first = ingest_dataset(base_dataset_json(title="Original Title"))
        original_pk = first.id

        second = ingest_dataset(base_dataset_json(title="Corrected Title"))

        assert second.id == original_pk
        assert Dataset.objects.count() == 1
        assert Dataset.objects.get().title == "Corrected Title"

    def test_reingesting_clears_and_rebuilds_children(self, db):
        first_data = base_dataset_json(keywords=["old-keyword"])
        dataset = ingest_dataset(first_data)
        assert dataset.keywords.count() == 1

        second_data = base_dataset_json(keywords=["new-keyword-1", "new-keyword-2"])
        dataset = ingest_dataset(second_data)

        assert dataset.keywords.count() == 2
        assert set(dataset.keywords.values_list("keyword", flat=True)) == {
            "new-keyword-1",
            "new-keyword-2",
        }

    def test_reingesting_preserves_dataset_scoped_aliases(self, db, sample_gazetteer):
        """The whole reason Dataset is updated in place rather than
        deleted and recreated: a dataset-scoped GazetteerAlias must
        survive the dataset being corrected/re-ingested."""
        dataset = ingest_dataset(base_dataset_json())
        camp_a = Gazetteer.objects.get(location="River Camp A")
        GazetteerAlias.objects.create(
            location=camp_a, alias="Camp A Alt", dataset=dataset
        )

        ingest_dataset(base_dataset_json(title="Updated Title"))

        assert GazetteerAlias.objects.filter(alias="Camp A Alt").exists()


class TestIngestWorksheetsAndFields:
    def test_creates_worksheets_and_fields(self, db):
        data = base_dataset_json(
            dataworksheets=[
                {
                    "name": "data",
                    "title": "Main data",
                    "description": "The main worksheet.",
                    "max_row": 100,
                    "max_col": 5,
                    "field_name_row": 1,
                    "n_data_row": 99,
                    "external": None,
                    "fields": [
                        {
                            "field_name": "SampleID",
                            "description": "Sample identifier",
                            "field_type": "id",
                            "units": None,
                            "method": None,
                            "levels": None,
                            "taxon_field": None,
                            "taxon_name": None,
                            "interaction_field": None,
                            "interaction_name": None,
                            "range": None,
                            "col_idx": 1,
                        }
                    ],
                }
            ]
        )

        dataset = ingest_dataset(data)

        assert dataset.worksheets.count() == 1
        worksheet = dataset.worksheets.get()
        assert worksheet.name == "data"
        assert DatasetFields.objects.filter(worksheet=worksheet).count() == 1
        field = DatasetFields.objects.get(worksheet=worksheet)
        assert field.field_name == "SampleID"
        assert field.col_idx == 1

    def test_missing_field_name_raises(self, db):
        data = base_dataset_json(
            dataworksheets=[
                {
                    "name": "data",
                    "max_row": 10,
                    "max_col": 1,
                    "fields": [{"field_type": "id", "col_idx": 1}],
                }
            ]
        )

        with pytest.raises(DatasetIngestError):
            ingest_dataset(data)


class TestIngestTaxa:
    def test_ingests_gbif_taxa(self, db):
        data = base_dataset_json(
            gbif_taxa=[
                {
                    "taxon_id": 12345,
                    "parent_id": None,
                    "taxon_name": "Panthera tigris",
                    "taxon_rank": "species",
                    "taxon_status": "accepted",
                    "worksheet_name": "data",
                }
            ]
        )

        dataset = ingest_dataset(data)

        assert dataset.taxa.count() == 1
        taxon = dataset.taxa.get()
        assert taxon.source == Taxa.SOURCE_GBIF
        assert taxon.taxon_name == "Panthera tigris"
        assert taxon.database_name is None

    def test_ingests_sequenced_taxa_with_group_metadata(self, db):
        data = base_dataset_json(
            sequenced_taxa={
                "SeqTaxa": {
                    "database_name": "UNITE",
                    "database_version": "version 7.2",
                    "database_link": "https://unite.ut.ee",
                    "taxon_index": [
                        {
                            "taxon_id": -1,
                            "parent_id": None,
                            "taxon_name": "Fungi",
                            "taxon_rank": "kingdom",
                            "taxon_status": "loaded",
                            "worksheet_name": None,
                        },
                        {
                            "taxon_id": -2,
                            "parent_id": -1,
                            "taxon_name": "Ascomycota",
                            "taxon_rank": "phylum",
                            "taxon_status": "loaded",
                            "worksheet_name": None,
                        },
                    ],
                }
            }
        )

        dataset = ingest_dataset(data)

        assert dataset.taxa.count() == 2
        for taxon in dataset.taxa.all():
            assert taxon.source == Taxa.SOURCE_SEQUENCE
            assert taxon.database_name == "UNITE"
            assert taxon.database_link == "https://unite.ut.ee"

    def test_no_taxa_data_ingests_cleanly(self, db):
        dataset = ingest_dataset(base_dataset_json(gbif_taxa=[], sequenced_taxa={}))

        assert dataset.taxa.count() == 0


class TestIngestLocations:
    def test_resolves_direct_gazetteer_match(self, db, sample_gazetteer):
        data = base_dataset_json(
            locations=[
                {"name": "River Camp A", "new_location": False, "wkt_wgs84": None}
            ]
        )

        dataset = ingest_dataset(data)

        location = dataset.locations.get()
        assert location.gazetteer_location.location == "River Camp A"

    def test_resolves_dataset_scoped_alias(self, db, sample_gazetteer):
        camp_a = Gazetteer.objects.get(location="River Camp A")

        # First ingest with no aliases, to get a real Dataset to scope the
        # alias to, then register the alias, then re-ingest referencing it.
        dataset = ingest_dataset(base_dataset_json())
        GazetteerAlias.objects.create(
            location=camp_a, alias="Camp A Nickname", dataset=dataset
        )

        data = base_dataset_json(
            locations=[
                {"name": "Camp A Nickname", "new_location": False, "wkt_wgs84": None}
            ]
        )
        dataset = ingest_dataset(data)

        location = dataset.locations.get()
        assert location.gazetteer_location.location == "River Camp A"

    def test_resolves_general_alias(self, db, sample_gazetteer):
        camp_b = Gazetteer.objects.get(location="River Camp B")
        GazetteerAlias.objects.create(
            location=camp_b, alias="Camp B General", dataset=None
        )

        data = base_dataset_json(
            locations=[
                {"name": "Camp B General", "new_location": False, "wkt_wgs84": None}
            ]
        )
        dataset = ingest_dataset(data)

        location = dataset.locations.get()
        assert location.gazetteer_location.location == "River Camp B"

    def test_unresolved_new_location_stores_own_geometry(self, db, sample_gazetteer):
        data = base_dataset_json(
            locations=[
                {
                    "name": "Brand New Site",
                    "new_location": True,
                    "wkt_wgs84": "POINT (117.7 4.8)",
                }
            ]
        )

        dataset = ingest_dataset(data)

        location = dataset.locations.get()
        assert location.gazetteer_location is None
        assert location.new_location is True
        assert location.geom_wgs84 == Point(117.7, 4.8, srid=4326)

    def test_invalid_wkt_raises(self, db, sample_gazetteer):
        data = base_dataset_json(
            locations=[
                {
                    "name": "Bad Geometry Site",
                    "new_location": True,
                    "wkt_wgs84": "NOT WKT",
                }
            ]
        )

        with pytest.raises(DatasetIngestError):
            ingest_dataset(data)


class TestBulkIngestCommand:
    """Test the ingest_datasets command.

    This is invoked as `python manage.py ingest_datasets` to bulk ingest a directory of
    JSON inputs. The test class provides a method to runs the command and the test
    checks the outcome:

    * Command line stdout as expected
    * DB populated with correct IDs
    * Index and hash resource files exported
    """

    def call_command(self, *args, **kwargs):
        out = StringIO()
        call_command(
            "ingest_datasets",
            *args,
            stdout=out,
            stderr=StringIO(),
            **kwargs,
        )
        return out.getvalue()

    def test_bulk_ingest(self, tmp_path, db):

        # Generate input directory with 3 data files
        data = base_dataset_json()
        ids = range(1000001, 1000004)
        for dataset_id in ids:
            data["zenodo"]["id"] = dataset_id
            with open(tmp_path / f"dataset_{dataset_id}.json", "w") as outfile:
                json.dump(data, outfile)

        # Run the command using the temporary path as the MEDIA_ROOT, also force DEBUG
        # mode to enable developer-mode handling of media files.
        with override_settings(MEDIA_ROOT=tmp_path, DEBUG=True):
            std_out = self.call_command(tmp_path)

        # Check output
        n_ids = len(ids)
        assert f"Succeeded: {n_ids}" in std_out

        # Check DB
        assert Dataset.objects.count() == n_ids
        assert {d.zenodo_record_id for d in Dataset.objects.all()} == set(ids)

        # Check resource files exist and contain expected content
        assert (tmp_path / "index.json").exists()
        assert (tmp_path / "hashes.json").exists()

        with open(tmp_path / "index.json") as index_file:
            index = json.load(index_file)
            assert len(index) == n_ids
            assert {r["zenodo_record_id"] for r in index} == set(ids)

        with open(tmp_path / "index.json", "rb") as index_file:
            index_hash = md5(index_file.read()).hexdigest()

        with open(tmp_path / "hashes.json") as hash_file:
            hashes = json.load(hash_file)

            assert "index.json" in hashes
            assert hashes["index.json"] == index_hash


class TestIngestProjects:
    def test_unknown_project_creates_placeholder_and_link(self, db):
        dataset = ingest_dataset(base_dataset_json(project_ids=[70]))

        project = Project.objects.get(id=70)
        assert list(dataset.projects.all()) == [project]
        assert project.title == ""
        assert str(project) == "Project 70 (no details yet)"

    def test_existing_project_keeps_its_details(self, db):
        Project.objects.create(id=70, title="Forest structure")

        dataset = ingest_dataset(base_dataset_json(project_ids=[70]))

        assert dataset.projects.get().title == "Forest structure"
        assert Project.objects.count() == 1

    def test_dataset_can_belong_to_several_projects(self, db):
        dataset = ingest_dataset(base_dataset_json(project_ids=[1, 2]))

        assert set(dataset.projects.values_list("id", flat=True)) == {1, 2}

    def test_reingesting_replaces_project_links(self, db):
        ingest_dataset(base_dataset_json(project_ids=[1, 2]))
        dataset = ingest_dataset(base_dataset_json(project_ids=[2, 3]))

        assert set(dataset.projects.values_list("id", flat=True)) == {2, 3}
        # Projects are shared, so the dropped link leaves project 1 in place.
        assert Project.objects.filter(id=1).exists()

    def test_duplicate_project_ids_raise(self, db):
        with pytest.raises(DatasetIngestError, match="duplicate"):
            ingest_dataset(base_dataset_json(project_ids=[70, 70]))

    def test_non_integer_project_ids_raise(self, db):
        with pytest.raises(DatasetIngestError, match="integers"):
            ingest_dataset(base_dataset_json(project_ids=["70"]))

        assert Dataset.objects.count() == 0
        assert Project.objects.count() == 0


def projects_csv(*rows: str, header="project_id,title,rationale,methods"):
    return BytesIO("\n".join([header, *rows]).encode("utf-8"))


class TestUpdateProjects:
    def test_creates_and_updates_projects(self, db):
        Project.objects.create(id=1, title="Old title")

        result = update_projects(
            projects_csv("1,New title,Why,How", '2,Second,"Multi\nline",')
        )

        assert (result.created, result.updated, result.skipped) == (1, 1, [])
        assert Project.objects.get(id=1).title == "New title"
        assert Project.objects.get(id=2).rationale == "Multi\nline"

    def test_fills_in_placeholder_created_by_ingestion(self, db):
        dataset = ingest_dataset(base_dataset_json(project_ids=[70]))

        update_projects(projects_csv("70,Forest structure,,"))

        assert str(dataset.projects.get()) == "Project 70: Forest structure"

    def test_empty_cell_overwrites_with_blank(self, db):
        Project.objects.create(id=1, title="Title", methods="Old methods")

        update_projects(projects_csv("1,Title,,"))

        assert Project.objects.get(id=1).methods == ""

    def test_projects_not_in_file_are_kept(self, db):
        Project.objects.create(id=99, title="Not in the file")

        update_projects(projects_csv("1,Title,,"))

        assert Project.objects.get(id=99).title == "Not in the file"

    def test_bad_rows_are_skipped_and_reported(self, db):
        result = update_projects(
            projects_csv(
                "1,Good,,", "abc,Bad id,,", ",No id,,", "1,Repeat,,", "2,Good,,"
            )
        )

        assert result.created == 2
        assert result.skipped == [
            (3, "project_id 'abc' is not an integer"),
            (4, "project_id '' is not an integer"),
            (5, "project_id 1 appears more than once"),
        ]
        assert Project.objects.get(id=1).title == "Good"

    def test_handles_excel_byte_order_mark(self, db):
        file = BytesIO("﻿project_id,title,rationale,methods\n1,T,,".encode())

        assert update_projects(file).created == 1

    def test_wrong_columns_raise(self, db):
        with pytest.raises(ProjectIngestError, match="columns"):
            update_projects(projects_csv("1,Title", header="project_id,name"))

    def test_no_rows_raise(self, db):
        with pytest.raises(ProjectIngestError, match="no data rows"):
            update_projects(projects_csv())


class TestDatasetListProjectSearch:
    @pytest.fixture
    def datasets_in_projects(self, db):
        ingest_dataset(base_dataset_json(title="In project", project_ids=[70]))
        ingest_dataset(
            base_dataset_json(
                title="Not in project",
                zenodo={
                    **base_dataset_json()["zenodo"],
                    "id": 1000002,
                    "conceptrecid": 1000002,
                },
            )
        )
        update_projects(projects_csv("70,Forest structure models,,"))

    @pytest.mark.parametrize("query", ["forest structure", "70"])
    def test_finds_datasets_by_project_title_or_id(
        self, client, datasets_in_projects, query
    ):
        response = client.get(reverse("datasets:list"), {"q": query})

        titles = [d.title for d in response.context["datasets"]]
        assert titles == ["In project"]


class TestProjectPages:
    @pytest.fixture
    def projects_with_datasets(self, db):
        zenodo = base_dataset_json()["zenodo"]
        # Two versions of one dataset in project 70; only the latest counts.
        ingest_dataset(base_dataset_json(title="Old version", project_ids=[70]))
        ingest_dataset(
            base_dataset_json(
                title="New version",
                project_ids=[70],
                zenodo={**zenodo, "id": 1000002},
            )
        )
        ingest_dataset(
            base_dataset_json(
                title="Other dataset",
                project_ids=[80],
                zenodo={**zenodo, "id": 1000003, "conceptrecid": 1000003},
            )
        )
        update_projects(
            projects_csv(
                "70,Forest structure models,Why trees,Lidar",
                "80,Ant diversity,,",
            )
        )

    def test_list_shows_all_projects_with_latest_dataset_counts(
        self, client, projects_with_datasets
    ):
        response = client.get(reverse("datasets:project_list"))

        counts = {p.id: p.dataset_count for p in response.context["projects"]}
        assert counts == {70: 1, 80: 1}

    @pytest.mark.parametrize(
        ("query", "expected"),
        [("forest", [70]), ("lidar", [70]), ("80", [80]), ("nothing", [])],
    )
    def test_list_search(self, client, projects_with_datasets, query, expected):
        response = client.get(reverse("datasets:project_list"), {"q": query})

        assert [p.id for p in response.context["projects"]] == expected

    def test_detail_shows_latest_datasets_only(self, client, projects_with_datasets):
        response = client.get(reverse("datasets:project_detail", args=[70]))

        assert response.status_code == 200
        assert [d.title for d in response.context["datasets"]] == ["New version"]
        assert b"Forest structure models" in response.content

    def test_detail_for_placeholder_project(self, client, db):
        ingest_dataset(base_dataset_json(project_ids=[99]))

        response = client.get(reverse("datasets:project_detail", args=[99]))

        assert response.status_code == 200
        assert b"No details have been uploaded" in response.content

    def test_detail_unknown_project_404s(self, client, db):
        response = client.get(reverse("datasets:project_detail", args=[12345]))

        assert response.status_code == 404
