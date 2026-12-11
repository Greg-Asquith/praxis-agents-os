# apps/api/routes/files/create_file_html_view.py

"""Route for minting a signed view of one HTML file revision."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Query, Request

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep
from services.files.domain import FileHtmlViewGrant
from services.files.html_view import create_file_html_view as create_file_html_view_service

router = APIRouter()


@router.post("/{file_id}/html-view")
async def create_file_html_view(
    request: Request,
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
    file_id: Annotated[UUID, Path()],
    revision_id: Annotated[UUID | None, Query()] = None,
) -> FileHtmlViewGrant:
    workspace, _membership = workspace_context
    return await create_file_html_view_service(
        db,
        request=request,
        actor=actor,
        workspace=workspace,
        file_id=file_id,
        revision_id=revision_id,
    )
