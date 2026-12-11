# apps/api/routes/artifact_serving/view_file_revision.py

"""Serve a signed HTML file view without authentication cookies."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Query, Response

from core.database import set_session_tenant_context
from core.dependencies import AsyncDbSessionDep
from services.files.html_view import (
    require_valid_file_html_view_signature,
    serve_file_html_view,
)

router = APIRouter()


@router.get("/files/{file_id}/{revision_id}")
async def view_file_revision(
    file_id: Annotated[UUID, Path()],
    revision_id: Annotated[UUID, Path()],
    workspace_id: Annotated[UUID, Query()],
    expires: Annotated[int, Query()],
    sig: Annotated[str, Query(min_length=1)],
    db: AsyncDbSessionDep,
) -> Response:
    require_valid_file_html_view_signature(
        workspace_id=workspace_id,
        file_id=file_id,
        revision_id=revision_id,
        expires=expires,
        signature=sig,
    )
    await set_session_tenant_context(db, workspace_id=workspace_id)
    return await serve_file_html_view(
        db, workspace_id=workspace_id, file_id=file_id, revision_id=revision_id
    )
