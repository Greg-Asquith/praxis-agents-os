# apps/api/services/agents/runtime/execute/stream.py

"""Consume Pydantic AI stream events for execute_run."""

import asyncio
from collections.abc import AsyncIterable, Sequence
from contextlib import suppress
from dataclasses import replace
from time import monotonic
from typing import Any
from uuid import UUID

from pydantic_ai import Agent, DeferredToolResults, RunContext
from pydantic_ai.agent import AgentRunEvents
from pydantic_ai.capabilities import AgentNode, Hooks, NodeResult
from pydantic_ai.exceptions import UserError
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    NativeToolCallPart,
    NativeToolReturnPart,
)
from pydantic_ai.run import AgentRunResultEvent

from models.agent_run import AgentRun
from services.agents.runtime.approval_events import (
    build_deferred_tool_result_metadata,
    emit_live_deferred_tool_event,
    is_deferred_tool_resume_event,
)
from services.agents.runtime.checkpoint_messages import checkpoint_messages
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.dispatch import record_native_tool_invocation_audit_event
from services.agents.runtime.events import EventTranslationState, emit_agent_stream_event
from services.agents.runtime.interrupted_history import InterruptedHistory
from services.agents.runtime.progress_review.checkpoint import install_progress_review_checkpoint
from services.agents.runtime.progress_review.grant import SavedProgressReviews
from services.agents.runtime.progress_review.save_progress_review import save_progress_review
from services.agents.runtime.sinks import EventSink
from services.ai_usage.agent_run_accounting import AgentRunMeteringContext

CHECKPOINT_TIMEOUT = 3.0


async def consume_stream(
    stream: AsyncIterable[Any],
    *,
    deps: RuntimeDeps,
    run: AgentRun,
    deferred_tool_results: DeferredToolResults | None,
    event_sink: EventSink,
    live_deferred_result_ids: set[str] | None = None,
    messages_so_far: list[ModelMessage] | None = None,
    checkpoint_hooks: Hooks | None = None,
    interrupted_history: InterruptedHistory | None = None,
    history: Sequence[ModelMessage] = (),
    client_message_id: str | None = None,
    metering: AgentRunMeteringContext | None = None,
) -> tuple[Any | None, list[ModelMessage]]:
    if messages_so_far is None:
        messages_so_far = []
    terminal_result = None
    state = EventTranslationState()
    session_lock = asyncio.Lock()
    deferred_tool_call_ids = (
        set(deferred_tool_results.approvals) if deferred_tool_results is not None else set()
    )
    if checkpoint_hooks is not None and interrupted_history is not None:

        @checkpoint_hooks.on.after_node_run(timeout=CHECKPOINT_TIMEOUT)
        async def checkpoint_node(
            ctx: RunContext[RuntimeDeps], *, node: AgentNode, result: NodeResult
        ) -> NodeResult:
            if not isinstance(stream, AgentRunEvents) or not (
                Agent.is_model_request_node(node) or Agent.is_call_tools_node(node)
            ):
                return result
            messages = stream.new_messages()
            if Agent.is_model_request_node(result):
                # Tool returns enter SDK history only when the next model node starts.
                messages = [
                    *messages,
                    replace(result.request, run_id=ctx.run_id, conversation_id=ctx.conversation_id),
                ]
            messages_so_far[:] = messages
            checkpoint = interrupted_history.checkpoint
            with checkpoint.track(deadline_seconds=CHECKPOINT_TIMEOUT) as progress:
                async with session_lock:
                    await checkpoint_messages(
                        deps.db,
                        run=run,
                        conversation=deps.conversation,
                        owner_instance_id=deps.execution_control.owner_instance_id,
                        messages=messages,
                        checkpoint=checkpoint,
                        progress=progress,
                        usage=ctx.usage,
                        skip_initial_user_prompt=interrupted_history.skip_initial_user_prompt,
                        eager_tool_return_ids=interrupted_history.eager_tool_return_ids,
                        client_message_id=client_message_id,
                        tool_approval_metadata_by_call_id=(
                            build_deferred_tool_result_metadata(
                                message_history=history,
                                new_messages=messages,
                                deferred_tool_results=deferred_tool_results,
                            )
                            if deferred_tool_results is not None
                            else None
                        ),
                    )
            return result

    if checkpoint_hooks is not None and metering is not None:
        # Context tiers apply per request, so each response is classified before usage is summed.
        @checkpoint_hooks.on.after_model_request
        def record_response_usage(
            ctx: RunContext[RuntimeDeps], *, request_context: Any, response: ModelResponse
        ) -> ModelResponse:
            metering.record_response(response.usage)
            return response

    if checkpoint_hooks is not None:
        grant = deps.execution_control.request_grant if deps.execution_control else None
        install_progress_review_checkpoint(checkpoint_hooks, root_grant=grant)
        if grant is not None:

            async def persist_progress_reviews(
                reviewed: RuntimeDeps,
                saved: SavedProgressReviews,
                requests_granted: int,
                steer_text: str | None,
            ) -> UUID:
                async with session_lock:
                    return await save_progress_review(
                        deps.db,
                        root_run=run,
                        saved=saved,
                        reviewed=reviewed,
                        requests_granted=requests_granted,
                        steer_text=steer_text,
                    )

            grant.persist = persist_progress_reviews

    try:
        async for event in stream:
            if isinstance(event, (ModelRequest, ModelResponse)):
                messages_so_far.append(event)
                continue
            if isinstance(event, AgentRunResultEvent):
                terminal_result = event.result
                continue
            if deferred_tool_results is not None and is_deferred_tool_resume_event(
                event,
                deferred_tool_call_ids=deferred_tool_call_ids,
            ):
                emitted_result_id = await emit_live_deferred_tool_event(
                    event_sink,
                    event,
                    deferred_tool_results=deferred_tool_results,
                )
                if emitted_result_id is not None and live_deferred_result_ids is not None:
                    live_deferred_result_ids.add(emitted_result_id)
                continue
            part = getattr(event, "part", None)
            if isinstance(part, NativeToolCallPart):
                state.native_tool_calls[part.tool_call_id] = part
                state.native_tool_call_started.setdefault(part.tool_call_id, monotonic())
            elif isinstance(part, NativeToolReturnPart):
                # Stream-observed wall time between call and return parts.
                started = state.native_tool_call_started.pop(part.tool_call_id, None)
                async with session_lock:
                    await record_native_tool_invocation_audit_event(
                        deps=deps,
                        call_part=state.native_tool_calls.pop(
                            part.tool_call_id,
                            None,
                        ),
                        return_part=part,
                        latency_ms=(
                            None if started is None else max(1, int((monotonic() - started) * 1000))
                        ),
                    )
            await emit_agent_stream_event(
                event_sink,
                event,
                run_id=str(run.id),
                state=state,
            )
    finally:
        if isinstance(stream, AgentRunEvents):
            try:
                # Teardown adds partial responses and completed tool returns to history.
                await stream.aclose()
            finally:
                # Cancellation can arrive before the SDK binds its run history.
                with suppress(UserError):
                    captured = stream.new_messages()
                    # A failed checkpoint can precede the SDK appending its next request.
                    if len(captured) >= len(messages_so_far):
                        messages_so_far[:] = captured
    return terminal_result, messages_so_far
