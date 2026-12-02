# apps/api/services/agents/runtime/checkpoint_messages.py

"""Commits completed messages before execution advances to the next node."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from pydantic_ai.messages import ModelMessage, ModelMessagesTypeAdapter, ModelRequest
from pydantic_ai.usage import RunUsage
from sqlalchemy.ext.asyncio import AsyncSession

from models.agent_run import AgentRun
from models.conversation import Conversation, ConversationMessage
from services.agent_runs.domain import RUN_STATUS_RUNNING, RUN_TRIGGER_EVENT, RUN_TRIGGER_SCHEDULED
from services.agent_runs.record_usage import record_run_usage
from services.agent_runs.settle_run_family import lock_run_family
from services.agents.runtime.execution_control import ExecutionInterruptedError, InterruptionReason
from services.agents.runtime.persistence import persist_new_messages, unpersisted_messages

# Pydantic AI adds these to a request as it sends it, which can be after the request was saved.
_INSTRUCTION_PART_KINDS = frozenset({"instruction-baseline", "instruction-delta"})


@dataclass
class MessageCheckpoint:
    """Tracks committed rows by their invocation-local SDK message index."""

    row_ids: list[UUID | None] = field(default_factory=list)
    # The interactive prompt, saved before the run starts, holds the run's first request.
    prompt_row_id: UUID | None = None

    @property
    def message_count(self) -> int:
        return len(self.row_ids)

    @property
    def row_count(self) -> int:
        return sum(row_id is not None for row_id in self.row_ids)


async def checkpoint_messages(
    db: AsyncSession,
    *,
    run: AgentRun,
    conversation: Conversation,
    owner_instance_id: str,
    messages: Sequence[ModelMessage],
    checkpoint: MessageCheckpoint,
    usage: RunUsage,
    skip_initial_user_prompt: bool,
    eager_tool_return_ids: set[str],
    client_message_id: str | None,
    tool_approval_metadata_by_call_id: Mapping[str, Mapping[str, Any]] | None,
) -> None:
    """Saves a completed suffix and advances its cursor only after commit."""
    from services.agents.runtime.run_persistence import usage_snapshot

    if len(messages) <= checkpoint.message_count:
        return
    family = await lock_run_family(db, run_id=run.id)
    if (
        run not in family
        or run.owner_instance_id != owner_instance_id
        or run.status != RUN_STATUS_RUNNING
    ):
        raise ExecutionInterruptedError(InterruptionReason.LEASE_LOST)
    if checkpoint.message_count:
        # The last saved request may have been saved before it was sent.
        last = checkpoint.message_count - 1
        row_id = checkpoint.row_ids[last] or (checkpoint.prompt_row_id if last == 0 else None)
        await _add_instruction_parts(db, row_id, messages[last])
    row_ids: list[UUID | None] = []
    for index in range(checkpoint.message_count, len(messages)):
        if index == 0 and skip_initial_user_prompt:
            await _add_instruction_parts(db, checkpoint.prompt_row_id, messages[0])
        pending = unpersisted_messages(
            messages[index : index + 1],
            skip_initial_user_prompt=skip_initial_user_prompt and index == 0,
            eager_tool_return_ids=eager_tool_return_ids,
        )
        rows = await persist_new_messages(
            db,
            conversation=conversation,
            run_id=run.id,
            messages=pending,
            client_message_id=client_message_id if index == 0 else None,
            tool_approval_metadata_by_call_id=tool_approval_metadata_by_call_id,
        )
        row_ids.append(rows[0].id if rows else None)
    if any(row_ids) and run.trigger in {RUN_TRIGGER_SCHEDULED, RUN_TRIGGER_EVENT}:
        conversation.unread = True
    await record_run_usage(db, run, usage_snapshot(usage))
    await db.commit()
    checkpoint.row_ids.extend(row_ids)


async def _add_instruction_parts(
    db: AsyncSession, row_id: UUID | None, message: ModelMessage
) -> None:
    """Adds the instruction record a saved request gained when it was sent.

    A later turn reads it to keep the same system prompt, so the prompt cache and the
    model's earlier reasoning stay valid.
    """
    if row_id is None or not isinstance(message, ModelRequest):
        return
    recorded = [
        part
        for part in ModelMessagesTypeAdapter.dump_python([message], mode="json")[0]["parts"]
        if part.get("part_kind") in _INSTRUCTION_PART_KINDS
    ]
    if not recorded:
        return
    row = await db.get(ConversationMessage, row_id)
    if row is None:
        return
    stored = row.parts.get("parts", [])
    missing = [part for part in recorded if part not in stored]
    if missing:
        row.parts = {**row.parts, "parts": [*stored, *missing]}
