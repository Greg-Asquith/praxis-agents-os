# apps/api/tests/services/agents/runtime/test_runtime_core.py

"""Runtime-core tests for sink/event translation and provider-free execution."""

import asyncio
import importlib
from contextlib import suppress
from dataclasses import dataclass
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from pydantic_ai import (
    Agent as PydanticAgent,
    DeferredToolResults,
    ToolApproved,
    ToolReturn,
)
from pydantic_ai.messages import (
    BinaryContent,
    FunctionToolResultEvent,
    ModelRequest,
    ModelResponse,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    ThinkingPart,
    ThinkingPartDelta,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai.usage import UsageLimits
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.settings import settings
from models.agent import Agent
from models.agent_run import AgentRun
from models.conversation import Conversation, ConversationMessage
from models.session import Session
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.agent_runs import create_agent_run
from services.agent_runs.domain import (
    RUN_STATUS_COMPLETED,
    RUN_STATUS_FAILED,
)
from services.agents.models.domain import ModelConfigurationError
from services.agents.runtime.approval_events import (
    emit_deferred_tool_resume_events,
)
from services.agents.runtime.completion_contract import ScheduleCompletionContract
from services.agents.runtime.events import (
    EVENT_DONE,
    EVENT_ERROR,
    EVENT_MESSAGE_DELTA,
    EVENT_MESSAGE_END,
    EVENT_MESSAGE_START,
    EVENT_RUN_STATUS,
    EVENT_TOOL_CALL,
    EVENT_TOOL_RESULT,
    EventTranslationState,
    emit_agent_stream_event,
)
from services.agents.runtime.execute_run import execute_run
from services.agents.runtime.loop import build_runtime_agent
from services.agents.runtime.sinks import CollectingSink
from services.agents.runtime.tools.contract import RuntimeToolDefinition
from services.agents.runtime.tools.registry import RUNTIME_TOOL_CATALOG, register_tool_definition
from services.agents.runtime.worker import run_turn_worker
from tests.factories import build_user, build_workspace, build_workspace_membership

pytestmark = pytest.mark.asyncio

runtime_setup_module = importlib.import_module("services.agents.runtime.execute.setup")

PUBLIC_RESULT_PRESENCE_CASES = [
    pytest.param({}, {"model_only": "must-not-leak"}, id="absent"),
    pytest.param({"public_result": None}, None, id="null"),
    pytest.param({"public_result": False}, False, id="false"),
    pytest.param({"public_result": {"rows": []}}, {"rows": []}, id="object"),
]


@pytest.mark.parametrize(
    ("metadata", "expected"),
    PUBLIC_RESULT_PRESENCE_CASES,
)
async def test_public_result_round_trips_dispatch_stream_and_persistence(
    db_session: AsyncSession,
    runtime_context: "RuntimeContext",
    metadata: dict[str, object],
    expected: object,
) -> None:
    tool_name = "test_public_result_round_trip"

    def public_result_tool() -> ToolReturn[dict[str, object]]:
        return ToolReturn(
            return_value={"model_only": "must-not-leak"},
            metadata=metadata.copy(),
        )

    register_tool_definition(
        RuntimeToolDefinition(
            name=tool_name,
            function=public_result_tool,
            description="Return separate model and transcript results in tests.",
            configurable=False,
            max_public_result_chars=1_000,
        )
    )
    try:
        await _configure_agent_tools(
            db_session,
            agent_id=runtime_context.agent_id,
            tool_names=[tool_name],
            tool_policies={},
        )
        sink = CollectingSink(
            run_id=runtime_context.run_id,
            conversation_id=runtime_context.conversation_id,
        )

        await execute_run(
            db_session,
            conversation_id=runtime_context.conversation_id,
            run_id=runtime_context.run_id,
            user_prompt="Show the public result",
            sink=sink,
            model=TestModel(call_tools=[tool_name]),
        )

        [tool_event] = [event for event in sink.events if event.event == EVENT_TOOL_RESULT]
        assert tool_event.data["result"] == expected
        assert type(tool_event.data["result"]) is type(expected)
        messages = (
            await db_session.scalars(
                select(ConversationMessage)
                .where(ConversationMessage.conversation_id == runtime_context.conversation_id)
                .order_by(ConversationMessage.sequence)
            )
        ).all()
        [tool_message] = [message for message in messages if message.role == "tool"]
        [tool_part] = [
            part for part in tool_message.parts["parts"] if part.get("part_kind") == "tool-return"
        ]
        assert tool_part["content"] == {"model_only": "must-not-leak"}
        persisted_metadata = tool_part.get("metadata")
        if "public_result" in metadata:
            assert isinstance(persisted_metadata, dict)
            assert "public_result" in persisted_metadata
            assert persisted_metadata["public_result"] == metadata["public_result"]
            assert type(persisted_metadata["public_result"]) is type(metadata["public_result"])
        else:
            assert (
                not isinstance(persisted_metadata, dict)
                or "public_result" not in persisted_metadata
            )
    finally:
        RUNTIME_TOOL_CATALOG.pop(tool_name, None)


@dataclass(frozen=True)
class RuntimeContext:
    user_id: UUID
    workspace_id: UUID
    agent_id: UUID
    conversation_id: UUID
    run_id: UUID


async def test_event_translation_emits_message_and_tool_events() -> None:
    """The stream translator maps Pydantic AI events to the owned runtime contract."""
    agent = PydanticAgent(TestModel(), name="runtime-translator")

    @agent.tool_plain
    def add(a: int, b: int) -> int:
        return a + b

    run_id = uuid4()
    conversation_id = uuid4()
    sink = CollectingSink(run_id=run_id, conversation_id=conversation_id)
    state = EventTranslationState()

    async with agent.run_stream_events("compute something") as stream:
        async for event in stream:
            await emit_agent_stream_event(sink, event, run_id=str(run_id), state=state)

    event_names = [event.event for event in sink.events]
    assert EVENT_TOOL_CALL in event_names
    assert EVENT_TOOL_RESULT in event_names
    assert EVENT_MESSAGE_START in event_names
    assert EVENT_MESSAGE_DELTA in event_names
    assert EVENT_MESSAGE_END in event_names
    assert [event.data["seq"] for event in sink.events] == list(range(1, len(sink.events) + 1))


async def test_event_translation_ends_an_open_message_replaced_at_its_index() -> None:
    sink = CollectingSink(run_id=uuid4(), conversation_id=uuid4())
    state = EventTranslationState()

    for event in (
        PartStartEvent(index=0, part=TextPart(content="first")),
        PartStartEvent(index=0, part=TextPart(content="second")),
    ):
        await emit_agent_stream_event(sink, event, run_id="run", state=state)

    assert [(event.event, event.data["message_id"]) for event in sink.events] == [
        ("message.start", "run:assistant:1"),
        ("message.delta", "run:assistant:1"),
        ("message.end", "run:assistant:1"),
        ("message.start", "run:assistant:2"),
        ("message.delta", "run:assistant:2"),
    ]


async def test_event_translation_emits_thinking_from_part_start_and_delta() -> None:
    """Thinking parts stream over the message channel without leaking signatures."""
    run_id = uuid4()
    sink = CollectingSink(run_id=run_id, conversation_id=uuid4())
    state = EventTranslationState()

    await emit_agent_stream_event(
        sink,
        PartStartEvent(index=0, part=ThinkingPart(content="Let me think")),
        run_id=str(run_id),
        state=state,
    )

    assert [event.event for event in sink.events] == [EVENT_MESSAGE_START, EVENT_MESSAGE_DELTA]
    message_id = sink.events[0].data["message_id"]
    assert sink.events[0].data["channel"] == "thinking"
    assert sink.events[1].data == {
        "run_id": str(run_id),
        "conversation_id": str(sink.conversation_id),
        "seq": 2,
        "message_id": message_id,
        "text": "Let me think",
    }

    await emit_agent_stream_event(
        sink,
        PartDeltaEvent(index=0, delta=ThinkingPartDelta(content_delta=" more")),
        run_id=str(run_id),
        state=state,
    )
    assert sink.events[-1].event == EVENT_MESSAGE_DELTA
    assert sink.events[-1].data["message_id"] == message_id
    assert sink.events[-1].data["text"] == " more"

    event_count = len(sink.events)
    await emit_agent_stream_event(
        sink,
        PartDeltaEvent(
            index=0,
            delta=ThinkingPartDelta(content_delta=None, signature_delta="signature"),
        ),
        run_id=str(run_id),
        state=state,
    )
    assert len(sink.events) == event_count


async def test_rich_tool_result_streams_metadata_without_file_bytes() -> None:
    sink = CollectingSink(run_id=uuid4(), conversation_id=uuid4())
    metadata = {"source": "image", "file_id": "file-1", "name": "screen.png"}

    await emit_agent_stream_event(
        sink,
        FunctionToolResultEvent(
            part=ToolReturnPart(
                tool_name="read_file",
                tool_call_id="read-image",
                content=[
                    metadata,
                    BinaryContent(
                        data=b"must-not-enter-sse",
                        media_type="image/png",
                        identifier="file-1",
                    ),
                ],
            )
        ),
        run_id=str(uuid4()),
        state=EventTranslationState(),
    )

    [event] = sink.events
    assert event.event == EVENT_TOOL_RESULT
    assert event.data["result"] == metadata


async def test_deferred_resume_replay_only_replays_deferred_tool_results() -> None:
    """New tool results produced after resume should not become orphan replay events."""
    deferred_tool_call_id = "deferred-tool-call"
    fresh_tool_call_id = "fresh-tool-call"
    sink = CollectingSink(run_id=uuid4(), conversation_id=uuid4())

    await emit_deferred_tool_resume_events(
        sink,
        message_history=[
            ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="approved_tool",
                        args={"value": 1},
                        tool_call_id=deferred_tool_call_id,
                    )
                ]
            )
        ],
        new_messages=[
            ModelRequest(
                parts=[
                    ToolReturnPart(
                        tool_name="approved_tool",
                        content="approved",
                        tool_call_id=deferred_tool_call_id,
                    )
                ]
            ),
            ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="fresh_tool",
                        args={"value": 2},
                        tool_call_id=fresh_tool_call_id,
                    )
                ]
            ),
            ModelRequest(
                parts=[
                    ToolReturnPart(
                        tool_name="fresh_tool",
                        content="fresh",
                        tool_call_id=fresh_tool_call_id,
                    )
                ]
            ),
        ],
        deferred_tool_results=DeferredToolResults(
            approvals={deferred_tool_call_id: ToolApproved(override_args={"value": 10})}
        ),
    )

    assert [(event.event, event.data["tool_call_id"]) for event in sink.events] == [
        (EVENT_TOOL_CALL, deferred_tool_call_id),
        (EVENT_TOOL_RESULT, deferred_tool_call_id),
    ]
    assert sink.events[0].data["args"] == {"value": 10}
    assert sink.events[1].data["result"] == "approved"


@pytest_asyncio.fixture
async def runtime_context(db_session: AsyncSession) -> RuntimeContext:
    user = build_user(email=f"runtime-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"runtime-{uuid4().hex[:8]}")
    membership = build_workspace_membership(
        workspace_id=workspace.id,
        user_id=user.id,
    )
    db_session.add_all([user, workspace, membership])
    await db_session.flush()

    agent = Agent(
        name="Runtime Agent",
        slug=f"runtime-agent-{uuid4().hex[:8]}",
        instructions="Reply plainly.",
        workspace_id=workspace.id,
        created_by=user.id,
        model_provider="openai",
        model="gpt-6-luna",
    )
    db_session.add(agent)
    await db_session.flush()

    conversation = Conversation(
        user_id=user.id,
        workspace_id=workspace.id,
        created_by=user.id,
        active_agent_id=agent.id,
    )
    db_session.add(conversation)
    await db_session.flush()

    run = await create_agent_run(
        db_session,
        conversation_id=conversation.id,
        agent_id=agent.id,
        workspace_id=workspace.id,
        user_id=user.id,
        trigger="interactive",
    )

    return RuntimeContext(
        user_id=user.id,
        workspace_id=workspace.id,
        agent_id=agent.id,
        conversation_id=conversation.id,
        run_id=run.id,
    )


@pytest.mark.parametrize(
    ("provider", "model", "window", "override"),
    [
        ("openai", "gpt-6-luna", 1_050_000, None),
        ("openai", "gpt-6-sol", 1_050_000, 12345),
        ("azure", "example-deployment", 128_000, None),
    ],
)
async def test_runtime_backstop_uses_resolved_window_or_absolute_override(
    db_session, runtime_context, monkeypatch, provider, model, window, override
) -> None:
    agent = await db_session.get(Agent, runtime_context.agent_id)
    agent.model_provider = provider
    agent.model = model
    monkeypatch.setattr(settings, "AGENT_RUN_TOTAL_TOKENS_LIMIT", override)
    monkeypatch.setattr(settings, "AGENT_RUN_TOTAL_TOKENS_WINDOW_MULTIPLIER", 8)
    monkeypatch.setattr(settings, "AGENT_RUN_CACHED_TOKEN_WEIGHT", 0.1)
    monkeypatch.setattr(settings, "AZURE_OPENAI_CONTEXT_WINDOW", window)
    runtime = build_runtime_agent(agent, model=TestModel())
    assert runtime.usage_limits.total_tokens_limit == (override or 8 * window)
    assert runtime.usage_limits.cached_token_weight == 0.1
    assert runtime.usage_limits.request_limit == agent.max_steps


async def test_execute_run_persists_messages_usage_and_events(
    db_session: AsyncSession,
    runtime_context: RuntimeContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "AGENT_RUN_TOTAL_TOKENS_LIMIT", 1_000_000)
    agent = await db_session.get(Agent, runtime_context.agent_id)
    assert agent is not None
    assert agent.max_steps is not None
    assert (
        build_runtime_agent(
            agent,
            model=TestModel(),
        ).usage_limits.total_tokens_limit
        == settings.AGENT_RUN_TOTAL_TOKENS_LIMIT
    )

    tightened = build_runtime_agent(
        agent,
        model=TestModel(),
        completion_contract=ScheduleCompletionContract(
            required=False,
            max_requests=2,
            max_total_tokens=100,
        ),
    ).usage_limits
    assert tightened.request_limit == agent.max_steps
    assert tightened.hard_request_limit == 2
    assert tightened.total_tokens_limit == min(settings.AGENT_RUN_TOTAL_TOKENS_LIMIT, 100)

    non_widening = build_runtime_agent(
        agent,
        model=TestModel(),
        completion_contract=ScheduleCompletionContract(
            required=False,
            max_requests=agent.max_steps + 1,
            max_total_tokens=settings.AGENT_RUN_TOTAL_TOKENS_LIMIT + 1,
        ),
    ).usage_limits
    assert non_widening.request_limit == agent.max_steps
    assert non_widening.total_tokens_limit == settings.AGENT_RUN_TOTAL_TOKENS_LIMIT

    sink = CollectingSink(
        run_id=runtime_context.run_id,
        conversation_id=runtime_context.conversation_id,
    )

    result = await execute_run(
        db_session,
        conversation_id=runtime_context.conversation_id,
        run_id=runtime_context.run_id,
        user_prompt="Hello",
        sink=sink,
        model=TestModel(call_tools=[]),
    )

    assert result.output == "success (no tool calls)"
    assert result.new_message_count == 2
    assert result.run.status == RUN_STATUS_COMPLETED
    assert result.run.model_name == "openai:gpt-6-luna"
    assert result.run.requests == 1
    assert result.run.output_tokens is not None

    messages = (
        await db_session.scalars(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == runtime_context.conversation_id)
            .order_by(ConversationMessage.sequence)
        )
    ).all()
    assert [message.sequence for message in messages] == [1, 2]
    assert [message.role for message in messages] == ["user", "assistant"]
    assert all(message.metadata_json["source"] == "pydantic_ai" for message in messages)
    assert messages[0].parts["kind"] == "request"
    assert messages[1].parts["kind"] == "response"

    stored_run = await db_session.get(AgentRun, runtime_context.run_id)
    assert stored_run is not None
    assert stored_run.status == RUN_STATUS_COMPLETED

    event_names = [event.event for event in sink.events]
    assert event_names[0] == EVENT_RUN_STATUS
    assert EVENT_MESSAGE_DELTA in event_names
    assert event_names[-2:] == [EVENT_RUN_STATUS, EVENT_DONE]
    assert _joined_message_deltas(sink) == result.output


async def test_execute_run_has_no_open_transaction_while_streaming(
    db_session: AsyncSession,
    runtime_context: RuntimeContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stream_entered = asyncio.Event()
    release_stream = asyncio.Event()
    sink = CollectingSink(
        run_id=runtime_context.run_id,
        conversation_id=runtime_context.conversation_id,
    )

    class BlockingStream:
        async def __aenter__(self):
            return self

        async def __aexit__(self, _exc_type, _exc, _traceback) -> bool:
            return False

        def __aiter__(self):
            return self

        async def __anext__(self):
            stream_entered.set()
            await release_stream.wait()
            raise StopAsyncIteration

    class BlockingAgent:
        def run_stream_events(self, *_args, **_kwargs) -> BlockingStream:
            return BlockingStream()

    from services.agents.runtime.loop import RuntimeAgent

    fake_runtime_agent = RuntimeAgent(
        agent=BlockingAgent(),
        resolved_model=SimpleNamespace(
            qualified_id="openai:gpt-6-luna",
            provider="openai",
            model="gpt-6-luna",
            pricing_region=None,
        ),
        usage_limits=UsageLimits(),
        history_trimmer=SimpleNamespace(watermark_key=None),
    )
    monkeypatch.setattr(
        runtime_setup_module,
        "build_runtime_agent",
        lambda _agent, **_kwargs: fake_runtime_agent,
    )

    task = asyncio.create_task(
        execute_run(
            db_session,
            conversation_id=runtime_context.conversation_id,
            run_id=runtime_context.run_id,
            user_prompt="Hello",
            sink=sink,
        )
    )

    await asyncio.wait_for(stream_entered.wait(), timeout=30)
    assert not db_session.in_transaction()

    release_stream.set()
    with pytest.raises(RuntimeError, match="stream ended without a terminal result"):
        await task


async def test_execute_run_commits_failed_status_before_reraising(
    db_session: AsyncSession,
    runtime_context: RuntimeContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "OPENAI_API_KEY", None)
    sink = CollectingSink(
        run_id=runtime_context.run_id,
        conversation_id=runtime_context.conversation_id,
    )

    with pytest.raises(ModelConfigurationError):
        await execute_run(
            db_session,
            conversation_id=runtime_context.conversation_id,
            run_id=runtime_context.run_id,
            user_prompt="Hello",
            sink=sink,
        )
    await db_session.rollback()

    stored_run = await db_session.get(AgentRun, runtime_context.run_id)
    assert stored_run is not None
    assert stored_run.status == RUN_STATUS_FAILED
    assert stored_run.started_at is not None
    assert stored_run.failed_at is not None
    assert stored_run.error_code == "model_provider_not_configured"
    assert "No API key is configured" in (stored_run.error_message or "")

    event_names = [event.event for event in sink.events]
    assert event_names == [EVENT_RUN_STATUS, EVENT_RUN_STATUS, EVENT_ERROR, EVENT_DONE]
    assert sink.events[-2].data["code"] == "model_provider_not_configured"
    assert sink.events[-1].data["status"] == RUN_STATUS_FAILED


async def test_worker_renews_lease_while_turn_is_running(
    committed_db_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A long lease means a slow heartbeat under load can't lose it before the first renewal.
    monkeypatch.setattr(settings, "AGENT_RUN_LEASE_TTL_SECONDS", 30)
    monkeypatch.setattr(settings, "AGENT_RUN_HEARTBEAT_INTERVAL_SECONDS", 0.1)

    runtime_context = await _create_committed_runtime_context(committed_db_session_factory)
    stream_entered = asyncio.Event()
    release_stream = asyncio.Event()
    sink = CollectingSink(
        run_id=runtime_context.run_id,
        conversation_id=runtime_context.conversation_id,
    )

    async def delayed_stream(_messages, _agent_info):
        stream_entered.set()
        await release_stream.wait()
        yield "durable reply"

    task = asyncio.create_task(
        run_turn_worker(
            run_id=runtime_context.run_id,
            conversation_id=runtime_context.conversation_id,
            workspace_id=runtime_context.workspace_id,
            user_id=runtime_context.user_id,
            user_prompt="Hello",
            sink=sink,
            model=FunctionModel(stream_function=delayed_stream, model_name="delayed"),
            client_message_id="lease-test",
        )
    )

    try:
        await asyncio.wait_for(stream_entered.wait(), timeout=30)
        async with committed_db_session_factory() as db:
            first_lease = await db.scalar(
                select(AgentRun.lease_expires_at).where(AgentRun.id == runtime_context.run_id)
            )
        assert first_lease is not None

        async def renewed_run() -> AgentRun:
            while True:
                async with committed_db_session_factory() as db:
                    run = await db.get(AgentRun, runtime_context.run_id)
                    assert run is not None and run.lease_expires_at is not None
                    if run.lease_expires_at > first_lease:
                        return run
                await asyncio.sleep(0.05)

        renewed = await asyncio.wait_for(renewed_run(), timeout=30)
        assert renewed.status == "running"

        release_stream.set()
        await asyncio.wait_for(task, timeout=30)

        async with committed_db_session_factory() as db:
            run = await db.get(AgentRun, runtime_context.run_id)
            assert run is not None
            assert run.status == RUN_STATUS_COMPLETED
            assert run.lease_expires_at is None

            messages = (
                await db.scalars(
                    select(ConversationMessage)
                    .where(ConversationMessage.conversation_id == runtime_context.conversation_id)
                    .order_by(ConversationMessage.sequence)
                )
            ).all()
            assert [message.role for message in messages] == ["user", "assistant"]
            assert messages[0].client_message_id == "lease-test"
    finally:
        release_stream.set()
        if not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        await _delete_committed_runtime_context(committed_db_session_factory, runtime_context)


def _joined_message_deltas(sink: CollectingSink) -> str:
    return "".join(
        event.data["text"] for event in sink.events if event.event == EVENT_MESSAGE_DELTA
    )


async def _configure_agent_tools(
    db: AsyncSession,
    *,
    agent_id: UUID,
    tool_names: list[str],
    tool_policies: dict[str, str] | None = None,
) -> None:
    agent = await db.get(Agent, agent_id)
    assert agent is not None
    agent.tool_names = tool_names
    agent.tool_policies = tool_policies
    await db.flush()


async def _create_committed_runtime_context(
    session_factory: async_sessionmaker[AsyncSession],
) -> RuntimeContext:
    async with session_factory() as db:
        user = build_user(email=f"runtime-committed-{uuid4().hex}@example.com")
        workspace = build_workspace(slug=f"runtime-committed-{uuid4().hex[:8]}")
        membership = build_workspace_membership(
            workspace_id=workspace.id,
            user_id=user.id,
        )
        db.add_all([user, workspace, membership])
        await db.flush()

        agent = Agent(
            name="Committed Runtime Agent",
            slug=f"committed-runtime-agent-{uuid4().hex[:8]}",
            instructions="Reply plainly.",
            workspace_id=workspace.id,
            created_by=user.id,
            model_provider="openai",
            model="gpt-6-luna",
        )
        db.add(agent)
        await db.flush()

        conversation = Conversation(
            user_id=user.id,
            workspace_id=workspace.id,
            created_by=user.id,
            active_agent_id=agent.id,
        )
        db.add(conversation)
        await db.flush()

        run = await create_agent_run(
            db,
            conversation_id=conversation.id,
            agent_id=agent.id,
            workspace_id=workspace.id,
            user_id=user.id,
            trigger="interactive",
        )
        await db.commit()

    return RuntimeContext(
        user_id=user.id,
        workspace_id=workspace.id,
        agent_id=agent.id,
        conversation_id=conversation.id,
        run_id=run.id,
    )


async def _delete_committed_runtime_context(
    session_factory: async_sessionmaker[AsyncSession],
    context: RuntimeContext,
) -> None:
    async with session_factory() as db:
        await db.execute(
            delete(ConversationMessage).where(
                ConversationMessage.conversation_id == context.conversation_id
            )
        )
        await db.execute(
            delete(AgentRun).where(AgentRun.conversation_id == context.conversation_id)
        )
        await db.execute(delete(Conversation).where(Conversation.id == context.conversation_id))
        await db.execute(delete(Agent).where(Agent.id == context.agent_id))
        await db.execute(
            delete(WorkspaceMembership).where(
                WorkspaceMembership.workspace_id == context.workspace_id
            )
        )
        await db.execute(delete(Session).where(Session.user_id == context.user_id))
        await db.execute(
            update(User).where(User.id == context.user_id).values(default_workspace_id=None)
        )
        await db.execute(delete(User).where(User.id == context.user_id))
        await db.execute(delete(Workspace).where(Workspace.id == context.workspace_id))
        await db.commit()
