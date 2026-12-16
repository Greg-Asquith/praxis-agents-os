# apps/api/tests/services/conversations/test_create_conversation_stream.py

"""Tests for conversation create-stream helpers."""

import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.agent import Agent
from models.audit_event import AuditEvent
from models.integration_context import ActiveContextSelection
from services.agents.runtime.sinks import StreamSink
from services.agents.runtime.stream_protocol import DoneEvent
from services.conversations.create_conversation_stream import (
    _apply_initial_active_context,
    _CloseAfterTitleTaskSink,
)
from services.integrations.context.schemas import ActiveContextTargets
from tests.factories import (
    build_conversation,
    build_external_credential,
    build_integration_connection,
    build_integration_resource,
    build_user,
    build_workspace,
    build_workspace_membership,
)

pytestmark = pytest.mark.asyncio


async def test_title_task_sink_forwards_done_before_waiting_to_close() -> None:
    release_title = asyncio.Event()

    async def slow_title_task() -> None:
        await release_title.wait()

    title_task = asyncio.create_task(slow_title_task())
    stream_sink = StreamSink(run_id=uuid4(), conversation_id=uuid4())
    title_update_sink = _CloseAfterTitleTaskSink(
        stream_sink,
        title_task,
        wait_timeout_seconds=0.01,
    )

    await asyncio.wait_for(
        title_update_sink.emit(DoneEvent(status="completed")),
        timeout=30,
    )

    assert not title_task.done()
    assert not title_task.cancelled()
    frame = await asyncio.wait_for(stream_sink.next_frame(), timeout=30)
    assert "event: done" in frame

    await title_update_sink.close()
    release_title.set()
    await title_task


async def test_new_conversation_applies_the_default_only_when_no_selection_is_sent(
    db_session: AsyncSession,
) -> None:
    user = build_user(email=f"default-start-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"default-start-{uuid4().hex[:8]}")
    credential = build_external_credential(principal_fingerprint=uuid4().hex.ljust(64, "0"))
    db_session.add_all([user, workspace, credential])
    await db_session.flush()
    db_session.add(build_workspace_membership(workspace_id=workspace.id, user_id=user.id))
    connection = build_integration_connection(
        credential=credential, user=user, workspace=workspace, status="active"
    )
    db_session.add(connection)
    await db_session.flush()
    resource = build_integration_resource(connection=connection, enabled=True)
    unset, cleared = (build_conversation(user=user, workspace=workspace) for _ in range(2))
    db_session.add_all([resource, unset, cleared])
    await db_session.flush()
    agent = Agent(
        name="Client Agent",
        slug="client-agent",
        instructions="Help the client.",
        workspace_id=workspace.id,
        created_by=user.id,
        default_active_context={
            "targets": [{"type": "resource", "integration_resource_id": str(resource.id)}]
        },
    )

    for conversation, requested in (
        (unset, None),
        (cleared, ActiveContextTargets(targets=[])),
    ):
        await _apply_initial_active_context(
            db_session,
            request=None,
            actor=user,
            workspace=workspace,
            agent=agent,
            conversation_id=conversation.id,
            requested=requested,
        )

    selections = (
        await db_session.execute(
            select(
                ActiveContextSelection.conversation_id,
                ActiveContextSelection.integration_resource_id,
            )
        )
    ).all()
    assert selections == [(unset.id, resource.id)]
    audit = await db_session.scalar(
        select(AuditEvent).where(AuditEvent.resource_id == str(unset.id))
    )
    assert audit is not None
    assert audit.details["source"] == "agent_default"
