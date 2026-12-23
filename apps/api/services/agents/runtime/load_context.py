# apps/api/services/agents/runtime/load_context.py

"""Load database rows needed to execute an agent run."""

import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.auth import AuthorizationError
from core.exceptions.general import ConflictError, NotFoundError
from core.settings import settings
from models.agent import Agent
from models.agent_run import AgentRun
from models.conversation import Conversation
from models.files import File, FileFolder, FileReference
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.agent_runs.settle_run_family import lock_run_family
from services.agents.runtime.subagents.build_subagent import runtime_agent_for_run
from services.datasets.list_datasets import list_conversation_datasets
from services.datasets.utils import dataset_is_incomplete
from services.files.utils import file_for_revision, get_visible_file_revision
from services.files.visibility import visible_file_filter
from services.workspaces.utils import get_active_membership
from utils.content import ContentScope

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AvailableFile:
    """Conversation-attached file metadata safe for prompt injection."""

    id: UUID
    name: str
    category: str
    media_type: str
    size_bytes: int
    processing_status: str
    folder_name: str | None = None


@dataclass(frozen=True)
class AvailableDataset:
    """What the runtime prompt lists about one dataset of the conversation."""

    alias: str
    tool_name: str
    row_count: int
    columns: tuple[str, ...]
    incomplete: bool


async def load_run_context(
    db: AsyncSession,
    *,
    conversation_id: UUID,
    run_id: UUID,
    populate_existing: bool = False,
    lock_run: bool = False,
) -> tuple[AgentRun, Conversation, Agent]:
    """Load a run with its conversation and the agent it executes as, sub-agents included."""
    run_stmt = select(AgentRun).where(
        AgentRun.id == run_id,
        AgentRun.deleted == False,  # noqa: E712
    )
    if lock_run:
        await lock_run_family(db, run_id=run_id)
        run_stmt = run_stmt.execution_options(populate_existing=True)
    if populate_existing:
        run_stmt = run_stmt.execution_options(populate_existing=True)
    run = await db.scalar(run_stmt)
    if run is None:
        raise NotFoundError(
            "Agent run not found",
            resource_type="agent_run",
            resource_id=str(run_id),
        )
    if run.conversation_id != conversation_id:
        raise ConflictError(
            "Agent run does not belong to this conversation",
            conflicting_resource="agent_run",
            details={
                "run_id": str(run.id),
                "run_conversation_id": str(run.conversation_id),
                "requested_conversation_id": str(conversation_id),
            },
        )

    conversation_stmt = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.deleted == False,  # noqa: E712
    )
    if populate_existing:
        conversation_stmt = conversation_stmt.execution_options(populate_existing=True)
    conversation = await db.scalar(conversation_stmt)
    if conversation is None:
        raise NotFoundError(
            "Conversation not found",
            resource_type="conversation",
            resource_id=str(conversation_id),
        )

    agent_stmt = select(Agent).where(
        Agent.id == run.agent_id,
        Agent.deleted == False,  # noqa: E712
    )
    if populate_existing:
        agent_stmt = agent_stmt.execution_options(populate_existing=True)
    agent = await db.scalar(agent_stmt)
    if agent is None:
        raise NotFoundError(
            "Agent not found",
            resource_type="agent",
            resource_id=str(run.agent_id),
        )

    workspace = await db.get(Workspace, run.workspace_id)
    return run, conversation, runtime_agent_for_run(run, agent, workspace=workspace)


async def load_available_files(
    db: AsyncSession,
    conversation: Conversation,
) -> list[AvailableFile]:
    """Load files attached to a conversation for the runtime prompt block."""
    rows = (
        await db.execute(
            select(File, FileFolder.name, FileReference.file_revision_id)
            .join(FileReference, FileReference.file_id == File.id)
            .outerjoin(
                FileFolder,
                (FileFolder.id == File.folder_id)
                & (FileFolder.workspace_id == conversation.workspace_id)
                & FileFolder.deleted.is_(False),
            )
            .where(
                FileReference.workspace_id == conversation.workspace_id,
                FileReference.target_type == "conversation",
                FileReference.target_id == conversation.id,
                File.is_tool_result.is_(False),
                visible_file_filter(conversation.workspace_id),
            )
            .order_by(FileReference.created_at.desc(), File.id.desc())
            .limit(settings.AVAILABLE_FILES_MAX_LISTED)
        )
    ).all()
    available = []
    for file, folder_name, pin in rows:
        if file.scope == ContentScope.PLATFORM:
            try:
                revision = await get_visible_file_revision(
                    db,
                    workspace_id=conversation.workspace_id,
                    file=file,
                    revision_id=pin,
                )
            except NotFoundError:
                continue
            file = file_for_revision(file, revision)
        available.append(
            AvailableFile(
                id=file.id,
                name=file.name,
                category=file.category,
                media_type=file.content_type,
                size_bytes=file.size_bytes,
                processing_status=file.processing_status,
                folder_name=folder_name,
            )
        )
    return available


async def load_available_datasets(
    db: AsyncSession, conversation: Conversation
) -> list[AvailableDataset]:
    """Loads the conversation's datasets, without the column names of untrusted content."""
    datasets = await list_conversation_datasets(
        db, workspace_id=conversation.workspace_id, conversation_id=conversation.id
    )
    return [
        AvailableDataset(
            alias=dataset.alias,
            tool_name=dataset.tool_name,
            row_count=dataset.row_count,
            columns=()
            if dataset.tainted
            else tuple(column["name"] for column in dataset.schema_json),
            incomplete=dataset_is_incomplete(dataset),
        )
        for dataset in datasets
    ]


async def load_actor_context(
    db: AsyncSession,
    run: AgentRun,
) -> tuple[User, Workspace, WorkspaceMembership]:
    """Load the active workspace membership exposed to runtime dependencies."""
    user = await db.get(User, run.user_id)
    if user is None:
        raise NotFoundError(
            "Agent run user not found",
            resource_type="user",
            resource_id=str(run.user_id),
        )

    workspace = await db.get(Workspace, run.workspace_id)
    if workspace is None:
        raise NotFoundError(
            "Agent run workspace not found",
            resource_type="workspace",
            resource_id=str(run.workspace_id),
        )

    membership = await get_active_membership(
        db,
        workspace_id=run.workspace_id,
        user_id=run.user_id,
    )
    if membership is None:
        raise AuthorizationError("Agent run user no longer has access to this workspace")

    return user, workspace, membership
