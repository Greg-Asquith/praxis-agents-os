# apps/api/services/agents/runtime/checkpoint_messages.py

"""Commits completed messages before execution advances to the next node."""

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from time import monotonic
from typing import Any
from uuid import UUID

from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
)
from pydantic_ai.usage import RunUsage
from sqlalchemy import cast, func, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from models.agent_run import AgentRun
from models.conversation import Conversation, ConversationMessage
from services.agent_runs.domain import RUN_STATUS_RUNNING, RUN_TRIGGER_EVENT, RUN_TRIGGER_SCHEDULED
from services.agent_runs.record_usage import record_run_usage
from services.agent_runs.settle_run_family import lock_run_family
from services.agents.runtime.execution_control import ExecutionInterruptedError, InterruptionReason
from services.agents.runtime.persistence import (
    SENT_INSTRUCTIONS_KEY,
    persist_new_messages,
    unpersisted_messages,
)

# Pydantic AI adds these to a request as it sends it, which can be after the request was saved.
_INSTRUCTION_PART_KINDS = frozenset({"instruction-baseline", "instruction-delta"})


@dataclass
class CheckpointProgress:
    """Times each step of one checkpoint, so a failure log can name the slow one."""

    deadline_seconds: float
    step: str = "wait_for_session"
    steps_ms: dict[str, int] = field(default_factory=dict)
    attachment_count: int = 0
    attachment_bytes: int = 0
    _step_started: float = field(default_factory=monotonic)

    def enter(self, step: str) -> None:
        self.stop()
        self.step = step

    def stop(self) -> None:
        now = monotonic()
        elapsed = int((now - self._step_started) * 1000)
        self.steps_ms[self.step] = self.steps_ms.get(self.step, 0) + elapsed
        self._step_started = now

    def count_attachments(self, messages: Sequence[ModelMessage]) -> None:
        sizes = [
            len(item.data)
            for message in messages
            for part in message.parts
            for content in [getattr(part, "content", None)]
            for item in (content if isinstance(content, (list, tuple)) else [content])
            if isinstance(item, BinaryContent)
        ]
        self.attachment_count, self.attachment_bytes = len(sizes), sum(sizes)

    def log_fields(self) -> dict[str, object]:
        return {
            "checkpoint_step": self.step,
            "checkpoint_steps_ms": self.steps_ms,
            "checkpoint_elapsed_ms": sum(self.steps_ms.values()),
            "checkpoint_deadline_seconds": self.deadline_seconds,
            "attachment_count": self.attachment_count,
            "attachment_bytes": self.attachment_bytes,
        }


@dataclass
class MessageCheckpoint:
    """Tracks committed rows by their invocation-local SDK message index."""

    row_ids: list[UUID | None] = field(default_factory=list)
    # The interactive prompt, saved before the run starts, holds the run's first request.
    prompt_row_id: UUID | None = None
    # Set while a checkpoint runs, and kept when it fails.
    progress: CheckpointProgress | None = None

    @contextmanager
    def track(self, *, deadline_seconds: float) -> Iterator[CheckpointProgress]:
        self.progress = progress = CheckpointProgress(deadline_seconds)
        try:
            yield progress
        except BaseException:
            progress.stop()
            raise
        self.progress = None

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
    progress: CheckpointProgress,
) -> None:
    """Saves a completed suffix and advances its cursor only after commit."""
    from services.agents.runtime.run_persistence import usage_snapshot

    if len(messages) <= checkpoint.message_count:
        return
    progress.count_attachments(messages)
    progress.enter("lock_run")
    family = await lock_run_family(db, run_id=run.id)
    if (
        run not in family
        or run.owner_instance_id != owner_instance_id
        or run.status != RUN_STATUS_RUNNING
    ):
        raise ExecutionInterruptedError(InterruptionReason.LEASE_LOST)
    progress.enter("save_instructions")
    if checkpoint.message_count:
        # The last saved request may have been saved before it was sent.
        last = checkpoint.message_count - 1
        row_id = checkpoint.row_ids[last] or (checkpoint.prompt_row_id if last == 0 else None)
        await _save_sent_instructions(db, conversation, row_id, messages[last])
    elif skip_initial_user_prompt:
        await _save_sent_instructions(db, conversation, checkpoint.prompt_row_id, messages[0])
    progress.enter("save_messages")
    row_ids: list[UUID | None] = []
    for index in range(checkpoint.message_count, len(messages)):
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
    progress.enter("record_usage")
    await record_run_usage(db, run, usage_snapshot(usage))
    progress.enter("commit")
    await db.commit()
    checkpoint.row_ids.extend(row_ids)


async def _save_sent_instructions(
    db: AsyncSession, conversation: Conversation, row_id: UUID | None, message: ModelMessage
) -> None:
    """Saves the instruction record a stored request gained when it was sent.

    A later turn reads it to keep the same system prompt, so the prompt cache and the
    model's earlier reasoning stay valid.
    """
    if row_id is None or not isinstance(message, ModelRequest):
        return
    # Select the parts before serialising, so attachments are never encoded here.
    recorded = [part for part in message.parts if part.part_kind in _INSTRUCTION_PART_KINDS]
    if not recorded:
        return
    [sent] = ModelMessagesTypeAdapter.dump_python([ModelRequest(parts=recorded)], mode="json")
    await db.execute(
        update(ConversationMessage)
        .where(
            ConversationMessage.id == row_id,
            ConversationMessage.conversation_id == conversation.id,
            ConversationMessage.workspace_id == conversation.workspace_id,
        )
        .values(
            {
                ConversationMessage.metadata_json: func.coalesce(
                    ConversationMessage.metadata_json, cast({}, JSONB)
                ).op("||")(cast({SENT_INSTRUCTIONS_KEY: sent["parts"]}, JSONB))
            }
        )
        .execution_options(synchronize_session=False)
    )
