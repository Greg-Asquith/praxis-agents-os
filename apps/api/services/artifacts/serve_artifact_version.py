# apps/api/services/artifacts/serve_artifact_version.py

"""Render one artifact version without depending on its credential type."""

import asyncio
from uuid import UUID

from fastapi import Response
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import NotFoundError
from models.artifacts import Artifact
from services.artifacts.domain import ARTIFACT_CONTENT_TYPES, serving_headers
from services.artifacts.render_document import (
    RENDERED_ARTIFACT_TYPES,
    render_artifact_document,
)
from services.artifacts.utils import artifact_revision_ref, get_artifact_revision
from services.artifacts.widgets import render_widget_document
from services.artifacts.widgets.render_artifact_page import render_artifact_page
from services.artifacts.widgets.schemas import read_widget_settings
from services.storage.errors import StorageNotFoundError
from services.storage.factory import get_storage_provider
from services.storage.paths import build_content_disposition


async def serve_artifact_version(
    db: AsyncSession,
    *,
    artifact: Artifact,
    version_id: UUID,
    download: bool = False,
) -> Response:
    revision = await get_artifact_revision(db, artifact=artifact, version_id=version_id)
    provider = get_storage_provider()
    ref = artifact_revision_ref(revision.object_key, scope=revision.scope)
    try:
        stored = await provider.stat_object(ref)
        content = await provider.get_object(ref) if stored is not None else None
    except StorageNotFoundError as exc:
        raise NotFoundError("Artifact not found") from exc
    if stored is None:
        raise NotFoundError("Artifact not found")
    if artifact.artifact_type == "image-ref":
        if not stored.content_type or not stored.content_type.startswith("image/"):
            raise NotFoundError("Artifact not found")
        content_type = stored.content_type
    else:
        content_type = ARTIFACT_CONTENT_TYPES[artifact.artifact_type]
    # Opening shows Markdown and CSV as a page; a download keeps the raw file.
    rendered = not download and artifact.artifact_type in RENDERED_ARTIFACT_TYPES
    if rendered:
        content = await asyncio.to_thread(
            render_artifact_document,
            artifact_type=artifact.artifact_type,
            title=artifact.title,
            content=content,
        )
        content_type = "text/html; charset=utf-8"
    # The policy follows the version: one with settings is contained, whatever came after it.
    reads_data = artifact.artifact_type == "html" and revision.live_settings is not None
    if artifact.artifact_type == "widget" and not download:
        content = render_widget_document(
            title=artifact.title, content=content, settings=read_widget_settings(revision)
        )
    elif reads_data and not download:
        content = render_artifact_page(content)
    headers = serving_headers(
        artifact_type=artifact.artifact_type,
        content_type=content_type,
        rendered=rendered,
        reads_data=reads_data,
    )
    if download:
        disposition = build_content_disposition(f"{artifact.title}{revision.extension}")
        if disposition:
            headers["Content-Disposition"] = disposition
    return Response(
        content=content,
        headers=headers,
    )
