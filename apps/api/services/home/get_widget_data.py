# apps/api/services/home/get_widget_data.py

"""Reads the data behind one key of a widget: a slot, or a source on a connected account."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError, NotFoundError
from models.agent_run import AgentRun
from models.artifacts import Artifact, ArtifactRevision, LiveDataSnapshot
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.artifacts.utils import get_artifact_revision, get_artifact_row
from services.artifacts.widgets.get_source_data import get_source_data
from services.artifacts.widgets.schemas import (
    WidgetDataRead,
    WidgetDataRequest,
    WidgetSource,
    read_widget_settings,
)
from services.home.schemas import HomeWidgetEntry
from services.home.utils import read_home_layout
from services.integrations.account_reads.domain import AccountReader


async def get_widget_data(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
    artifact_id: UUID,
    request: WidgetDataRequest,
) -> WidgetDataRead:
    """Returns the data for a key this version declares.

    Any member can read a slot, because an agent wrote it to a widget they can already open.
    A source reads an account, so it has the checks in
    docs/architecture/account-reads-without-a-run.md.
    """
    artifact = await get_artifact_row(
        db, workspace_id=workspace.id, artifact_id=artifact_id, workspace_only=True
    )
    revision = await get_artifact_revision(db, artifact=artifact, version_id=request.version_id)
    settings = read_widget_settings(revision)
    if settings is not None:
        if any(slot.key == request.key for slot in settings.slots):
            return await _slot_data(db, artifact=artifact, key=request.key)
        for source in settings.sources:
            if source.key == request.key:
                return await _source_data(
                    db,
                    actor=actor,
                    workspace=workspace,
                    membership=membership,
                    artifact=artifact,
                    revision=revision,
                    source=source,
                    request=request,
                )
    raise NotFoundError("This widget has no such data", resource_type="artifact")


async def _slot_data(db: AsyncSession, *, artifact: Artifact, key: str) -> WidgetDataRead:
    snapshot = await db.scalar(
        select(LiveDataSnapshot).where(
            LiveDataSnapshot.workspace_id == artifact.workspace_id,
            LiveDataSnapshot.artifact_id == artifact.id,
            LiveDataSnapshot.source_key == key,
            LiveDataSnapshot.option == "",
            LiveDataSnapshot.connection_id.is_(None),
            LiveDataSnapshot.user_id.is_(None),
        )
    )
    if snapshot is None:
        return WidgetDataRead()
    return WidgetDataRead(data=snapshot.payload, saved_at=snapshot.saved_at)


async def _source_data(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    membership: WorkspaceMembership,
    artifact: Artifact,
    revision: ArtifactRevision,
    source: WidgetSource,
    request: WidgetDataRequest,
) -> WidgetDataRead:
    choices = source.option_values()
    if request.option is not None and request.option not in choices:
        raise AppValidationError("This source has no such choice", field="option")
    if revision.id != artifact.current_version_id:
        return WidgetDataRead(problem="old_version")
    entry = next(
        (
            item
            for item in read_home_layout(membership, workspace)
            if item.artifact_id == artifact.id
        ),
        None,
    )
    if entry is None and not await _saved_in_own_run(
        db, actor=actor, artifact=artifact, revision=revision
    ):
        return WidgetDataRead(problem="not_on_home")
    return await get_source_data(
        db,
        reader=AccountReader(
            user=actor,
            workspace=workspace,
            agent_id=source.agent_id,
            source_key=source.key,
            artifact_id=artifact.id,
            version_id=revision.id,
        ),
        artifact_id=artifact.id,
        source=source,
        option=_choice(source, entry, request.option),
        refresh_minutes=(entry and entry.refresh_minutes) or source.refresh_minutes,
        refresh=request.refresh,
    )


def _choice(source: WidgetSource, entry: HomeWidgetEntry | None, asked: str | None) -> str:
    """Returns what was asked for, then the person's last choice, then the source's default."""
    choices = source.option_values()
    remembered = entry.options.get(source.key) if entry is not None else None
    return next((item for item in (asked, remembered) if item in choices), choices[0])


async def _saved_in_own_run(
    db: AsyncSession, *, actor: User, artifact: Artifact, revision: ArtifactRevision
) -> bool:
    """Checks whether this person owns the run that saved this current version.

    Its card shows them the widget with data before they decide to add it.
    """
    # A restore is a person's, and leaves the run of an earlier version in place.
    if artifact.run_id is None or revision.created_by_agent_id is None:
        return False
    owner_id = await db.scalar(
        select(AgentRun.user_id).where(
            AgentRun.id == artifact.run_id, AgentRun.workspace_id == artifact.workspace_id
        )
    )
    return owner_id == actor.id
