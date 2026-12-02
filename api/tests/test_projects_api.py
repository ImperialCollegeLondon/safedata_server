"""Tests for the authenticated projects CSV upload endpoint."""

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from datasets.models import Project


def _upload_file(content: bytes):
    return SimpleUploadedFile("projects.csv", content, content_type="text/csv")


class TestProjectUpload:
    def test_requires_authentication(self, client, db):
        response = client.post(
            reverse("api:projects-upload"),
            {"file": _upload_file(b"project_id,title,rationale,methods\n1,T,,\n")},
        )

        assert response.status_code == 401
        assert Project.objects.count() == 0

    def test_saves_good_rows_and_reports_skipped(self, api_client_with_token, db):
        content = b"project_id,title,rationale,methods\n1,First,,\nabc,Bad,,\n"

        response = api_client_with_token.post(
            reverse("api:projects-upload"),
            {"file": _upload_file(content)},
            format="multipart",
        )

        assert response.status_code == 200
        assert response.json() == {
            "status": "ok",
            "created": 1,
            "updated": 0,
            "skipped": [{"row": 3, "reason": "project_id 'abc' is not an integer"}],
        }
        assert Project.objects.get(id=1).title == "First"

    def test_rejects_wrong_columns(self, api_client_with_token, db):
        response = api_client_with_token.post(
            reverse("api:projects-upload"),
            {"file": _upload_file(b"id,name\n1,T\n")},
            format="multipart",
        )

        assert response.status_code == 400
        assert "columns" in response.json()["detail"]

    def test_requires_a_file(self, api_client_with_token, db):
        response = api_client_with_token.post(
            reverse("api:projects-upload"), {}, format="multipart"
        )

        assert response.status_code == 400
