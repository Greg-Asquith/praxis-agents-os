# apps/api/services/agents/runtime/sinks.py

"""Runtime event sinks for tests, SSE routes, and scheduled execution."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from services.agents.runtime.stream_protocol import (
    DoneEvent,
    ErrorEvent,
    MessageDeltaEvent,
    MessageEndEvent,
    MessageStartEvent,
    RunStatusEvent,
    StreamEventPayload,
)

DEFAULT_STREAM_QUEUE_SIZE = 5_000
# Room above the delta limit for events a client can't do without.
STREAM_QUEUE_RESERVE = 500
STREAM_OVERFLOW_ERROR_CODE = "stream_overflowed"
_CLOSES_OPEN_MESSAGES = (RunStatusEvent, ErrorEvent, DoneEvent)


@dataclass(frozen=True)
class SinkEvent:
    """One sequenced runtime event emitted by an agent run."""

    event: str
    data: dict[str, Any]


class EventSink(Protocol):
    """Receives normalized runtime events from ``execute_run``."""

    async def emit(
        self,
        payload: StreamEventPayload,
    ) -> None:
        """Emit one event."""

    async def close(self) -> None:
        """Mark the sink complete."""


class SequencedSink:
    """Base sink that owns the run/conversation envelope and sequence numbers."""

    def __init__(self, *, run_id: UUID, conversation_id: UUID):
        self.run_id = run_id
        self.conversation_id = conversation_id
        self._seq = 0

    def _event(
        self,
        payload: StreamEventPayload,
    ) -> SinkEvent:
        self._seq += 1
        data = {
            "run_id": str(self.run_id),
            "conversation_id": str(self.conversation_id),
            "seq": self._seq,
        }
        data.update(payload.serialize_payload())
        return SinkEvent(event=payload.event_name, data=data)


class NullSink(SequencedSink):
    """Sink for scheduled/background runs where no live client is listening."""

    async def emit(
        self,
        payload: StreamEventPayload,
    ) -> None:
        self._event(payload)

    async def close(self) -> None:
        return None


class CollectingSink(SequencedSink):
    """In-memory sink used by runtime tests."""

    def __init__(self, *, run_id: UUID, conversation_id: UUID):
        super().__init__(run_id=run_id, conversation_id=conversation_id)
        self.events: list[SinkEvent] = []

    async def emit(
        self,
        payload: StreamEventPayload,
    ) -> None:
        self.events.append(self._event(payload))

    async def close(self) -> None:
        return None


class InvocationSink:
    """Keeps one invocation's events in protocol order and drops everything after its first ``done``."""

    def __init__(self, delegate: EventSink):
        self._delegate = delegate
        self._done_sent = False
        self._open_message_ids: list[str] = []

    @property
    def done_sent(self) -> bool:
        return self._done_sent

    async def emit(
        self,
        payload: StreamEventPayload,
    ) -> None:
        if self._done_sent:
            return
        if isinstance(payload, _CLOSES_OPEN_MESSAGES):
            await self._end_open_messages()
        elif isinstance(payload, MessageStartEvent):
            self._open_message_ids.append(payload.message_id)
        elif isinstance(payload, MessageEndEvent):
            if payload.message_id not in self._open_message_ids:
                return
            self._open_message_ids.remove(payload.message_id)
        if isinstance(payload, DoneEvent):
            self._done_sent = True
        await self._delegate.emit(payload)

    async def _end_open_messages(self) -> None:
        while self._open_message_ids:
            await self._delegate.emit(MessageEndEvent(message_id=self._open_message_ids.pop(0)))

    async def close(self) -> None:
        await self._delegate.close()


class StreamSink(SequencedSink):
    """Async queue sink that yields formatted SSE frames.

    Past ``max_queue_size`` queued events, text deltas are dropped and every
    other event still queues. Past the reserve above that, the stream ends with
    an error so the client recovers from the saved transcript.
    """

    def __init__(
        self,
        *,
        run_id: UUID,
        conversation_id: UUID,
        max_queue_size: int = DEFAULT_STREAM_QUEUE_SIZE,
        reserve: int = STREAM_QUEUE_RESERVE,
    ):
        super().__init__(run_id=run_id, conversation_id=conversation_id)
        self._queue: asyncio.Queue[SinkEvent | None] = asyncio.Queue()
        self._delta_limit = max_queue_size
        self._event_limit = max_queue_size + reserve
        # A message that lost one delta loses the rest, so its live text never has a gap.
        self._truncated_message_ids: set[str] = set()
        self._closed = False
        self._detached = False

    async def emit(
        self,
        payload: StreamEventPayload,
    ) -> None:
        if self._closed or self._detached:
            return
        if isinstance(payload, MessageDeltaEvent):
            if payload.message_id in self._truncated_message_ids:
                return
            if self._queue.qsize() >= self._delta_limit:
                self._truncated_message_ids.add(payload.message_id)
                return
        elif self._queue.qsize() >= self._event_limit:
            self._end_with_overflow_error()
            return
        self._queue.put_nowait(self._event(payload))

    def _end_with_overflow_error(self) -> None:
        self._queue.put_nowait(
            self._event(
                ErrorEvent(
                    code=STREAM_OVERFLOW_ERROR_CODE,
                    message="The live view fell behind. Refresh the conversation to see the agent's progress.",
                )
            )
        )
        self._queue.put_nowait(None)
        self._closed = True

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if not self._detached:
            self._queue.put_nowait(None)

    def detach(self) -> None:
        """Stop queueing events after the live HTTP client has gone away."""
        if self._detached:
            return
        self._detached = True
        while not self._queue.empty():
            self._queue.get_nowait()
        self._queue.put_nowait(None)

    @property
    def detached(self) -> bool:
        return self._detached

    async def next_frame(self) -> str | None:
        """Wait for and format the next SSE frame, or return None when closed."""
        event = await self._queue.get()
        if event is None:
            return None
        return format_sse_event(event)

    async def __aiter__(self) -> AsyncIterator[str]:
        while True:
            frame = await self.next_frame()
            if frame is None:
                break
            yield frame


def format_sse_event(event: SinkEvent) -> str:
    """Serialize one event as an SSE frame."""
    data = json.dumps(event.data, separators=(",", ":"))
    return f"event: {event.event}\ndata: {data}\n\n"
