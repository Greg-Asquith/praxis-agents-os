# apps/api/tests/scenarios/test_approval_history_span.py

"""A paused run resumes from its stored rows, and only while those rows are unchanged."""

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart, ToolReturnPart, UserPromptPart
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.database import set_session_tenant_context
from core.exceptions.general import ConflictError
from core.settings import settings
from models.conversation import Conversation, ConversationMessage
from services.agents.runtime.persistence import (
    SENT_INSTRUCTIONS_KEY,
    SYNTHESIZED_TOOL_RETURN_CONTENT,
    persist_new_messages,
)
from tests.support.approvals import suspended_history
from tests.support.scenario import (
    ToolCall,
    ToolTurn,
    build_scenario_agent,
    next_scenario_run,
    run_scenario,
    scripted_model,
)

pytestmark = pytest.mark.asyncio


async def _pause_after_turns(session_factory, *, lost_call: bool = False):
    context = await build_scenario_agent(
        session_factory,
        tool_names=["test_add_numbers"],
        tool_policies={"test_add_numbers": "approval"},
    )
    for index in range(3):
        if index:
            context = await next_scenario_run(session_factory, context)
        await run_scenario(
            session_factory,
            context,
            model=scripted_model(turns=[f"reply {index}"]),
            prompt=f"turn {index}",
        )
    if lost_call:
        async with session_factory() as db:
            await set_session_tenant_context(
                db, workspace_id=context.workspace_id, user_id=context.user_id
            )
            conversation = await db.get(Conversation, context.conversation_id)
            await persist_new_messages(
                db,
                conversation=conversation,
                run_id=context.run_id,
                messages=[ModelResponse(parts=[ToolCallPart("test_add_numbers", {}, "lost-call")])],
            )
            await db.commit()
    context = await next_scenario_run(session_factory, context)
    paused = await run_scenario(
        session_factory,
        context,
        model=scripted_model(
            turns=[ToolTurn((ToolCall("test_add_numbers", {"a": 2, "b": 3}, "approval-call"),))]
        ),
        prompt="Add the numbers.",
    )
    assert paused.run.status == "awaiting_approval"
    return context, paused.run


async def test_resume_rebuilds_the_starting_window_and_closes_only_earlier_calls(
    db_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "AGENT_HISTORY_DB_MAX_MESSAGES", 3)
    _context, run = await _pause_after_turns(db_session_factory, lost_call=True)

    history = await suspended_history(db_session_factory, run)

    # The run started from the last three rows: turn 2, its reply, and the lost call.
    assert history[0].parts[0] == UserPromptPart("turn 2", timestamp=history[0].parts[0].timestamp)
    returns = {
        part.tool_call_id: part
        for message in history
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    }
    assert returns["lost-call"].content == SYNTHESIZED_TOOL_RETURN_CONTENT
    assert "approval-call" not in returns


@pytest.mark.parametrize("changed", ["args", "instructions"])
async def test_resume_is_refused_when_a_stored_row_changes_after_the_pause(
    db_session_factory: async_sessionmaker[AsyncSession], changed: str
) -> None:
    context, run = await _pause_after_turns(db_session_factory)
    async with db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        rows = (
            await db.scalars(
                select(ConversationMessage)
                .where(ConversationMessage.conversation_id == context.conversation_id)
                .order_by(ConversationMessage.sequence)
            )
        ).all()
        if changed == "args":
            parts = dict(rows[-1].parts)
            parts["parts"] = [{**parts["parts"][0], "args": {"a": 200, "b": 3}}]
            rows[-1].parts = parts
        else:
            assert rows[0].metadata_json[SENT_INSTRUCTIONS_KEY]
            rows[0].metadata_json = {**rows[0].metadata_json, SENT_INSTRUCTIONS_KEY: []}
        await db.commit()

    with pytest.raises(ConflictError, match="changed after this approval"):
        await suspended_history(db_session_factory, run)


async def test_resume_is_refused_when_the_reviewed_call_differs_from_the_stored_rows(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _context, run = await _pause_after_turns(db_session_factory)
    state = run.metadata_json["approval_state"]
    [approval] = state["deferred_tool_requests"]["approvals"]
    approval["args"] = {"a": 200, "b": 3}

    with pytest.raises(ConflictError, match="changed after this approval"):
        await suspended_history(db_session_factory, run)
