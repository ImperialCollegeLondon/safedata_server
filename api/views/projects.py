"""API endpoint for uploading project details."""

import csv

from rest_framework.authentication import TokenAuthentication
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from datasets.projects import ProjectIngestError, update_projects


class ProjectUploadView(APIView):
    """Authenticated upload of a projects CSV file.

    Adds/edits Project rows keyed on project_id. Bad rows are skipped and
    listed in the response; the rest of the file is still saved.
    """

    authentication_classes = (TokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    parser_classes = (MultiPartParser,)

    def post(self, request, *args, **kwargs):
        uploaded_file = request.FILES.get("file")
        if uploaded_file is None:
            return Response(
                {"detail": "No file provided. Upload under the 'file' key."},
                status=400,
            )

        try:
            result = update_projects(uploaded_file.file)
        except (UnicodeDecodeError, csv.Error, ProjectIngestError) as exc:
            return Response({"detail": str(exc)}, status=400)

        return Response(
            {
                "status": "ok",
                "created": result.created,
                "updated": result.updated,
                "skipped": [
                    {"row": row, "reason": reason} for row, reason in result.skipped
                ],
            },
            status=200,
        )
