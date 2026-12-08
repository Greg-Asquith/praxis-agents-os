# apps/api/tests/support/sinks.py

"""In-memory event sink for runtime tests."""

from uuid import UUID

from services.agents.runtime.sinks import SequencedSink, SinkEvent
from services.agents.runtime.stream_protocol import StreamEventPayload


class CollectingSink(SequencedSink):
    """Keeps every emitted event for assertions."""

    def __init__(self, *, run_id: UUID, conversation_id: UUID):
        super().__init__(run_id=run_id, conversation_id=conversation_id)
        self.events: list[SinkEvent] = []

    async def emit(self, payload: StreamEventPayload) -> None:
        self.events.append(self._event(payload))

    async def close(self) -> None:
        return None
