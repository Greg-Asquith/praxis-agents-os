# apps/api/services/home/reset_home_widgets.py

"""Returns the caller's Home to the workspace default."""

from sqlalchemy.ext.asyncio import AsyncSession

from models.user import User
from models.workspace import Workspace
from services.home.list_home_widgets import list_home_widgets
from services.home.schemas import HomeWidgetsRead
from services.home.utils import lock_own_membership


async def reset_home_widgets(
    db: AsyncSession, *, actor: User, workspace: Workspace
) -> HomeWidgetsRead:
    membership = await lock_own_membership(db, actor=actor, workspace=workspace)
    membership.home_widgets = None
    await db.flush()
    return await list_home_widgets(db, actor=actor, workspace=workspace, membership=membership)
