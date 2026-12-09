# apps/api/routes/integrations/list_reusable_keys.py

"""List pasted keys from the actor's other workspaces."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from core.dependencies import AsyncDbSessionDep, CurrentUserDep, CurrentWorkspaceDep, require_owner
from services.integrations.connections import list_reusable_keys as list_reusable_keys_service
from services.integrations.connections.schemas import ReusableKeyRead

router = APIRouter(dependencies=[Depends(require_owner)])


@router.get("/connections/reusable-keys")
async def list_reusable_keys(
    provider_key: Annotated[str, Query(min_length=1, max_length=64)],
    db: AsyncDbSessionDep,
    actor: CurrentUserDep,
    workspace_context: CurrentWorkspaceDep,
) -> list[ReusableKeyRead]:
    workspace, _membership = workspace_context
    return await list_reusable_keys_service(
        db, actor=actor, workspace=workspace, provider_key=provider_key
    )
