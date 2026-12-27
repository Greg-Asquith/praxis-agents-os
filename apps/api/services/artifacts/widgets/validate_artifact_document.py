# apps/api/services/artifacts/widgets/validate_artifact_document.py

"""Checks the page of an HTML Artifact that has settings."""

from services.artifacts.utils import validate_artifact_content
from services.artifacts.widgets.schemas import ArtifactSettings
from services.artifacts.widgets.validate_widget_content import check_live_content


def validate_artifact_document(*, title: str, content: str, settings: ArtifactSettings) -> bytes:
    """Returns the page's bytes, or raises an error that names each construct to fix.

    Implements the content check under "Serving" in
    docs/architecture/artifacts-that-use-tools.md. A page keeps its own markup, and a tag in it
    can start a connection in a browser that doesn't read `Connection-Allowlist`.
    """
    data = validate_artifact_content(artifact_type="html", title=title, content=content)
    check_live_content(content, settings, page=True)
    return data
