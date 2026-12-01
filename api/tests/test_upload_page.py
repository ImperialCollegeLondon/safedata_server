"""Tests for the combined browser upload page."""

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from datasets.models import Project


@pytest.fixture
def logged_in_client(client, db):
    user = User.objects.create_user(username="uploader", password="testpass123")
    client.force_login(user)
    return client


def _messages(response):
    return [str(m) for m in response.context["messages"]]


class TestUploadPage:
    def test_requires_login(self, client, db):
        response = client.get(reverse("api:upload"))

        assert response.status_code == 302
        assert reverse("admin:login") in response["Location"]

    def test_shows_all_four_upload_forms(self, logged_in_client):
        response = logged_in_client.get(reverse("api:upload"))

        content = response.content.decode()
        for upload_type in ("gazetteer", "aliases", "dataset", "projects"):
            assert f'name="upload_type" value="{upload_type}"' in content

    @pytest.mark.parametrize("old_url", ["/gazetteer/upload/", "/datasets/upload/"])
    def test_old_upload_urls_redirect(self, client, old_url):
        response = client.get(old_url)

        assert response.status_code == 302
        assert response["Location"] == reverse("api:upload")

    def test_projects_upload_reports_created_and_skipped(self, logged_in_client):
        content = b"project_id,title,rationale,methods\n1,First,,\nabc,Bad,,\n"

        response = logged_in_client.post(
            reverse("api:upload"),
            {
                "upload_type": "projects",
                "file": SimpleUploadedFile("projects.csv", content),
            },
            follow=True,
        )

        assert _messages(response) == [
            "Projects uploaded: 1 created, 0 updated.",
            "Skipped row 3: project_id 'abc' is not an integer",
        ]
        assert Project.objects.get(id=1).title == "First"

    def test_missing_file_shows_error(self, logged_in_client):
        response = logged_in_client.post(
            reverse("api:upload"), {"upload_type": "projects"}, follow=True
        )

        assert _messages(response) == ["No file was provided."]
