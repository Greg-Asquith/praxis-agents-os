# apps/api/services/conversations/list_conversations.py

"""List conversations visible to the authenticated user in a workspace."""

from typing import Literal

from sqlalchemy import and_, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.agent import Agent
from models.agent_run import AgentRun
from models.conversation import (
    CONVERSATION_SOURCE_ARTIFACT,
    CONVERSATION_SOURCE_DELEGATED,
    CONVERSATION_STATUS_ACTIVE,
    CONVERSATION_STATUS_ARCHIVED,
    Conversation,
    ConversationPin,
)
from models.user import User
from models.workspace import Workspace
from services.agent_runs.domain import (
    RUN_STATUS_AWAITING_APPROVAL,
    RUN_STATUS_PENDING,
    RUN_STATUS_RUNNING,
)
from services.conversations.schemas import ConversationsListResponse
from services.conversations.utils import (
    project_conversation_list_row,
    readable_conversation_predicate,
    shared_conversation_predicate,
)
from services.workspaces.utils import READ_ROLES, require_workspace_role
from utils.pagination import paginate

ACTIVE_RUN_STATUSES = frozenset(
    {RUN_STATUS_PENDING, RUN_STATUS_RUNNING, RUN_STATUS_AWAITING_APPROVAL}
)


async def list_conversations(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    limit: int,
    offset: int,
    scope: Literal["mine", "workspace_shared", "all", "archived", "pinned"] = "mine",
) -> ConversationsListResponse:
    _, membership = await require_workspace_role(
        db, actor=actor, workspace_id=workspace.id, allowed_roles=READ_ROLES
    )
    audience = Conversation.user_id == actor.id
    if scope == "workspace_shared":
        audience = shared_conversation_predicate(workspace)
    elif scope in ("all", "pinned"):
        audience = readable_conversation_predicate(actor.id, workspace)
    filters = (
        Conversation.workspace_id == workspace.id,
        audience,
        # Archiving only changes the owner's lists.
        or_(
            Conversation.user_id != actor.id,
            Conversation.status
            == (
                CONVERSATION_STATUS_ARCHIVED if scope == "archived" else CONVERSATION_STATUS_ACTIVE
            ),
        ),
        Conversation.deleted == False,  # noqa: E712
        Conversation.source.notin_((CONVERSATION_SOURCE_DELEGATED, CONVERSATION_SOURCE_ARTIFACT)),
    )
    active_runs = (
        select(
            AgentRun.id.label("active_run_id"),
            AgentRun.conversation_id.label("conversation_id"),
            AgentRun.status.label("active_run_status"),
            # More than one active run is a lifecycle anomaly; project the newest one so the list remains stable without repairing data in a read path.
            func.row_number()
            .over(
                partition_by=AgentRun.conversation_id,
                order_by=(AgentRun.created_at.desc(), AgentRun.id.desc()),
            )
            .label("active_run_rank"),
        )
        .where(
            AgentRun.workspace_id == workspace.id,
            AgentRun.deleted == False,  # noqa: E712
            AgentRun.status.in_(ACTIVE_RUN_STATUSES),
        )
        .subquery()
    )
    stmt = (
        select(
            Conversation,
            Agent.name.label("agent_name"),
            active_runs.c.active_run_id,
            active_runs.c.active_run_status,
            User.display_name,
        )
        .outerjoin(
            Agent,
            and_(
                Conversation.active_agent_id == Agent.id,
                Agent.workspace_id == workspace.id,
            ),
        )
        .outerjoin(
            active_runs,
            and_(
                active_runs.c.conversation_id == Conversation.id,
                active_runs.c.active_run_rank == 1,
            ),
        )
        .outerjoin(User, and_(User.id == Conversation.user_id, User.deleted.is_(False)))
        .where(*filters)
    )
    if scope == "pinned":
        stmt = stmt.join(
            ConversationPin,
            and_(
                ConversationPin.conversation_id == Conversation.id,
                ConversationPin.workspace_id == workspace.id,
                ConversationPin.user_id == actor.id,
            ),
        )
    rows, total = await paginate(
        db,
        stmt,
        desc(func.coalesce(Conversation.last_message_at, Conversation.created_at)),
        Conversation.created_at.desc(),
        Conversation.id.desc(),
        limit=limit,
        offset=offset,
        scalars=False,
    )
    return ConversationsListResponse(
        conversations=[
            project_conversation_list_row(
                conversation,
                actor=actor,
                workspace=workspace,
                membership=membership,
                viewer=scope == "workspace_shared" or conversation.user_id != actor.id,
                owner_name=owner_name,
                agent_name=agent_name,
                active_run_id=active_run_id,
                active_run_status=active_run_status,
            )
            for conversation, agent_name, active_run_id, active_run_status, owner_name in rows
        ],
        total=total or 0,
        limit=limit,
        offset=offset,
    )
