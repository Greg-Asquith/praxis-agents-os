# apps/api/routes/integrations/get_default_context.py

"""Get the workspace's default active context and what it gives the caller."""

from uuid import UUID

from fastapi import APIRouter, Depends

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep, require_read
from services.integrations.context import get_default_context as get_default_context_service
from services.integrations.context.schemas import DefaultContextRead

router = APIRouter(dependencies=[Depends(require_read)])


@router.get("/context/default")
async def get_default_context(
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
    agent_id: UUID | None = None,
) -> DefaultContextRead:
    workspace, _membership = workspace_context
    return await get_default_context_service(
        db, actor=actor, workspace=workspace, agent_id=agent_id
    )
