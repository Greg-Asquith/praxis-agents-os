# apps/api/tests/services/artifacts/test_sweep_orphaned_live_data.py

"""The sweep removes saved data no widget shows, and nothing else."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.artifacts import LiveDataSnapshot
from services.artifacts.widgets.sweep_orphaned_live_data import sweep_orphaned_live_data
from tests.factories import (
    build_artifact,
    build_artifact_revision,
    build_user,
    build_workspace,
)
from tests.support.account_reads import add_account


async def test_keeps_data_only_for_a_live_widgets_current_slots(db_session: AsyncSession) -> None:
    workspace = build_workspace(slug=f"sweep-{uuid4().hex[:8]}")
    db_session.add(workspace)
    await db_session.flush()
    rows = {}
    for name, deleted in (("live", False), ("deleted", True)):
        artifact = build_artifact(
            workspace=workspace, artifact_type="widget", title=name, deleted=deleted
        )
        db_session.add(artifact)
        await db_session.flush()
        revision = build_artifact_revision(
            artifact=artifact,
            live_settings={"size": "small", "slots": [{"key": "orders", "description": "Open"}]},
        )
        db_session.add(revision)
        await db_session.flush()
        artifact.current_version_id = revision.id
        for key in ("orders", "removed"):
            rows[name, key] = LiveDataSnapshot(
                workspace_id=workspace.id,
                artifact_id=artifact.id,
                source_key=key,
                payload={},
                saved_at=datetime.now(UTC),
            )
    db_session.add_all(rows.values())
    await db_session.flush()

    await sweep_orphaned_live_data(db_session)

    left = await db_session.scalars(
        select(LiveDataSnapshot.id).where(LiveDataSnapshot.workspace_id == workspace.id)
    )
    assert left.all() == [rows["live", "orders"].id]


async def test_keeps_a_sources_answers_only_while_it_and_the_choice_are_declared(
    db_session: AsyncSession,
) -> None:
    user = build_user(email=f"sweep-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"sweep-{uuid4().hex[:8]}")
    db_session.add_all([user, workspace])
    await db_session.flush()
    connection, _ = await add_account(db_session, user=user, workspace=workspace)
    artifact = build_artifact(workspace=workspace, artifact_type="widget", title="Visits")
    db_session.add(artifact)
    await db_session.flush()
    revision = build_artifact_revision(
        artifact=artifact,
        live_settings={
            "size": "small",
            "sources": [
                {"key": "plain"},
                {"key": "visits", "switch": {"options": [{"value": "week"}, {"value": "month"}]}},
            ],
        },
    )
    db_session.add(revision)
    await db_session.flush()
    artifact.current_version_id = revision.id
    for key, option in (
        ("plain", ""),
        ("visits", "month"),
        ("visits", "removed"),
        ("removed", ""),
    ):
        db_session.add(
            LiveDataSnapshot(
                workspace_id=workspace.id,
                artifact_id=artifact.id,
                source_key=key,
                option=option,
                connection_id=connection.id,
                payload={},
                saved_at=datetime.now(UTC),
            )
        )
    # An answer read through a run has a person and no connection. It is not a slot's row.
    for key in ("plain", "removed"):
        db_session.add(
            LiveDataSnapshot(
                workspace_id=workspace.id,
                artifact_id=artifact.id,
                source_key=key,
                user_id=user.id,
                payload={},
                saved_at=datetime.now(UTC),
            )
        )
    await db_session.flush()

    await sweep_orphaned_live_data(db_session)

    left = await db_session.execute(
        select(LiveDataSnapshot.source_key, LiveDataSnapshot.option)
        .where(LiveDataSnapshot.workspace_id == workspace.id)
        .order_by(LiveDataSnapshot.source_key)
    )
    assert left.all() == [("plain", ""), ("plain", ""), ("visits", "month")]
