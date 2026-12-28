# apps/api/services/artifacts/get_artifact_data.py

"""Reads the data behind one key of an HTML Artifact for the person who has it open."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError, NotFoundError
from models.user import User
from models.workspace import Workspace
from services.artifacts.utils import get_artifact_revision, get_artifact_row
from services.artifacts.widgets.get_source_data import get_source_data
from services.artifacts.widgets.look_up_source import look_up_source
from services.artifacts.widgets.schemas import (
    ArtifactDataRequest,
    WidgetDataRead,
    read_artifact_settings,
)
from services.artifacts.widgets.utils import get_slot_data
from services.integrations.account_reads.domain import AccountReader


async def get_artifact_data(
    db: AsyncSession,
    *,
    actor: User,
    workspace: Workspace,
    artifact_id: UUID,
    request: ArtifactDataRequest,
) -> WidgetDataRead:
    """Returns the data for a key this version declares.

    Implements "Reads" in docs/architecture/artifacts-that-use-tools.md. The route proves the
    person is a member. This supplies checks 2 and 3: a workspace Artifact that the person can
    open, and its current version. `get_source_data` makes checks 4 to 6. Any member can read a
    slot, because an agent wrote it to an Artifact they can already open.

    A source with inputs is a lookup. It needs one value of the right type for each input, and
    any other key takes none.

    Raises:
        AppValidationError: For a choice the source doesn't have, or values that don't fit.
        NotFoundError: For an Artifact of another workspace or of the platform, one that isn't
            an HTML Artifact, or a key the version doesn't declare.
    """
    artifact = await get_artifact_row(
        db, workspace_id=workspace.id, artifact_id=artifact_id, workspace_only=True
    )
    revision = await get_artifact_revision(db, artifact=artifact, version_id=request.version_id)
    settings = read_artifact_settings(revision) if artifact.artifact_type == "html" else None
    if settings is not None:
        if any(slot.key == request.key for slot in settings.slots):
            return await get_slot_data(db, artifact=artifact, key=request.key)
        for source in settings.sources:
            if source.key != request.key:
                continue
            choices = source.option_values()
            if request.option is not None and request.option not in choices:
                raise AppValidationError("This source has no such choice", field="option")
            args = source.args_with(request.values or {}) if source.inputs else None
            fits = args is not None if source.inputs else request.values is None
            if not fits:
                raise AppValidationError("Fill in what this read asks for", field="values")
            if revision.id != artifact.current_version_id:
                return WidgetDataRead(problem="old_version")
            reader = AccountReader(
                user=actor,
                workspace=workspace,
                agent_id=source.agent_id,
                source_key=source.key,
                artifact_id=artifact.id,
                version_id=revision.id,
            )
            if args is not None:
                return await look_up_source(db, reader=reader, source=source, args=args)
            return await get_source_data(
                db,
                reader=reader,
                artifact_id=artifact.id,
                source=source,
                option=request.option or choices[0],
                refresh_minutes=source.refresh_minutes,
                refresh=request.refresh,
            )
    raise NotFoundError("This Artifact has no such data", resource_type="artifact")
