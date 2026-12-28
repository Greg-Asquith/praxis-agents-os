# apps/api/services/artifacts/widgets/get_source_data.py

"""Returns one source's data for a person, from a saved answer when it is recent enough."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_async_db_session_factory, set_session_tenant_context
from models.artifacts import LiveDataSnapshot
from services.artifacts.widgets.read_source import read_source
from services.artifacts.widgets.schemas import WidgetDataRead, WidgetSource
from services.integrations.account_reads.authorize_account_read import (
    allowed_read_tool,
    authorize_account_read,
)
from services.integrations.account_reads.domain import (
    AccountReader,
    AccountReadFailedError,
    AccountReadRefusedError,
    AuthorizedAccountRead,
    AuthorizedRunRead,
)

# A person clicking Refresh again and again gets the same answer for this long.
_REFRESH_FLOOR = timedelta(seconds=60)


@dataclass(frozen=True)
class _AnswerKey:
    """What a saved answer is for. People who read through one workspace connection share it."""

    artifact_id: UUID
    source_key: str
    option: str
    # None for a read through an Artifact run.
    connection_id: UUID | None
    # Set for a person's own connection and for a read through an Artifact run, so row-level
    # security keeps the answer to them.
    user_id: UUID | None
    source_hash: str


type _Answer = tuple[Any, datetime]
type _AuthorizedRead = AuthorizedAccountRead | AuthorizedRunRead

# The API runs as one instance, so one process sees every read under way.
_reads_under_way: dict[_AnswerKey, asyncio.Task[_Answer]] = {}


async def get_source_data(
    db: AsyncSession,
    *,
    reader: AccountReader,
    artifact_id: UUID,
    source: WidgetSource,
    option: str,
    refresh_minutes: int,
    refresh: bool = False,
) -> WidgetDataRead:
    """Reads as the person looking, and looks for a saved answer only once they may read it.

    Ends the caller's transaction before the provider is called.
    """
    about = {"option": option or None, "refresh_minutes": refresh_minutes}
    read: _AuthorizedRead
    try:
        if source.account is None:
            tool = await allowed_read_tool(
                db, reader=reader, tool_name=source.tool_name, through_run=True
            )
            read = AuthorizedRunRead(reader=reader, definition=tool)
        else:
            read = await authorize_account_read(
                db,
                reader=reader,
                tool_name=source.tool_name,
                integration_resource_id=source.account.integration_resource_id,
            )
    except AccountReadRefusedError as exc:
        return WidgetDataRead(problem=exc.reason, **about)

    # A run reads what this person may see, such as their part of the Knowledge Base.
    shared = isinstance(read, AuthorizedAccountRead) and not read.entry.is_personal
    key = _AnswerKey(
        artifact_id=artifact_id,
        source_key=source.key,
        option=option,
        connection_id=read.entry.connection_id if isinstance(read, AuthorizedAccountRead) else None,
        user_id=None if shared else reader.user.id,
        source_hash=source.answer_hash(option),
    )
    saved = await _saved_answer(db, key)
    if saved is not None:
        # Judged now, so a new refresh rate applies to an answer that is already saved.
        age = datetime.now(UTC) - saved[1]
        if age < (_REFRESH_FLOOR if refresh else timedelta(minutes=refresh_minutes)):
            return WidgetDataRead(data=saved[0], saved_at=saved[1], **about)

    await db.commit()
    problem = None
    try:
        saved = await _read_once(key, read, args=source.args_for(option))
    except (AccountReadFailedError, AccountReadRefusedError) as exc:
        problem = exc.reason
    data, saved_at = saved or (None, None)
    return WidgetDataRead(data=data, saved_at=saved_at, problem=problem, **about)


async def _saved_answer(db: AsyncSession, key: _AnswerKey) -> _Answer | None:
    row = await db.scalar(
        select(LiveDataSnapshot).where(
            LiveDataSnapshot.artifact_id == key.artifact_id,
            LiveDataSnapshot.source_key == key.source_key,
            LiveDataSnapshot.option == key.option,
            LiveDataSnapshot.connection_id == key.connection_id,
            LiveDataSnapshot.user_id.is_not_distinct_from(key.user_id),
            LiveDataSnapshot.source_hash == key.source_hash,
        )
    )
    return (row.payload, row.saved_at) if row is not None else None


async def _read_once(key: _AnswerKey, read: _AuthorizedRead, *, args: Mapping[str, Any]) -> _Answer:
    """Joins a read already under way for this answer, or starts one."""
    while True:
        task = _reads_under_way.get(key)
        joined = task is not None
        if task is None:
            task = asyncio.create_task(_read_and_save(key, read, args=args))
            _reads_under_way[key] = task
            task.add_done_callback(lambda done: _finish(key, done))
        try:
            # Shielded, so one person who leaves the page doesn't stop the read for the others.
            return await asyncio.shield(task)
        except AccountReadFailedError as exc:
            # The limit is each person's own, so another person's says nothing about this one.
            if joined and exc.reason == "daily_limit":
                continue
            raise


def _finish(key: _AnswerKey, task: asyncio.Task[_Answer]) -> None:
    del _reads_under_way[key]
    if not task.cancelled():
        # Marks the failure as seen when everyone who waited has gone.
        task.exception()


async def _read_and_save(
    key: _AnswerKey, read: _AuthorizedRead, *, args: Mapping[str, Any]
) -> _Answer:
    data = await read_source(read, args=args)
    saved_at = datetime.now(UTC)
    workspace_id = read.reader.workspace.id
    changes = {"source_hash": key.source_hash, "payload": data, "saved_at": saved_at}
    async with get_async_db_session_factory()() as db:
        await set_session_tenant_context(db, workspace_id=workspace_id, user_id=read.reader.user.id)
        await db.execute(
            insert(LiveDataSnapshot)
            .values(
                workspace_id=workspace_id,
                artifact_id=key.artifact_id,
                source_key=key.source_key,
                option=key.option,
                connection_id=key.connection_id,
                user_id=key.user_id,
                **changes,
            )
            .on_conflict_do_update(constraint="uq_live_data_snapshots_source", set_=changes)
        )
        await db.commit()
    return data, saved_at
