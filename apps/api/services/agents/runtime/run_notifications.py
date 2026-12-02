# apps/api/services/agents/runtime/run_notifications.py

"""Postgres notifications that reach agent runs hosted by another process."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping
from uuid import UUID

from asyncpg import Connection
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from core.settings import settings
from services.agent_runs.domain import RUN_STATUS_CANCELLED
from services.agent_runs.execution_state import read_execution_states
from services.agents.runtime.run_manager import RunTaskRegistry, run_task_registry

logger = logging.getLogger(__name__)

CANCEL_CHANNEL = "agent_run_cancel"
_KEEPALIVE_SECONDS = 30
_KEEPALIVE_TIMEOUT_SECONDS = 10
_RECONNECT_DELAYS_SECONDS = (1, 2, 5, 10, 30)
_QUEUE_SIZE = 1_000

NotificationHandler = Callable[[str], Awaitable[None]]


async def notify_runs_cancelled(db: AsyncSession, run_ids: Iterable[UUID]) -> None:
    """Queues one cancel notification per run; Postgres sends them only if the transaction commits."""
    await db.execute(
        text("SELECT pg_notify(:channel, run_id) FROM unnest(CAST(:run_ids AS text[])) AS run_id"),
        {"channel": CANCEL_CHANNEL, "run_ids": [str(run_id) for run_id in run_ids]},
    )


async def stop_cancelled_local_run(
    payload: str, *, registry: RunTaskRegistry = run_task_registry
) -> None:
    """Stops a run this process hosts once its own row confirms the cancel."""
    try:
        run_id = UUID(payload)
    except ValueError:
        return
    control = registry.execution_control(run_id)
    if control is None:
        return
    states = await read_execution_states(
        run_ids=(run_id,), workspace_id=control.workspace_id, user_id=control.user_id
    )
    state = states.get(run_id)
    if state is not None and state.status == RUN_STATUS_CANCELLED:
        registry.cancel(run_id)


class RunNotificationListener:
    """Holds one dedicated `LISTEN` connection and hands each payload to its handler in order.

    Notifications aren't durable: a payload sent while the connection is down is lost, so
    every handler needs a fallback, such as the lease heartbeat for cancel.
    """

    def __init__(
        self,
        handlers: Mapping[str, NotificationHandler],
        *,
        database_url: str | None = None,
    ) -> None:
        self._handlers = dict(handlers)
        self._database_url = database_url
        self._tasks: list[asyncio.Task[None]] = []
        self._queue: asyncio.Queue[tuple[str, str]] | None = None
        self._failures = 0
        self.listening = asyncio.Event()

    def start(self) -> None:
        """Connects in the background; startup never waits for or fails on the database."""
        if self._tasks:
            return
        self._queue = asyncio.Queue(maxsize=_QUEUE_SIZE)
        self.listening = asyncio.Event()
        self._tasks = [
            asyncio.create_task(self._listen(), name="agent-run-notifications"),
            asyncio.create_task(
                self._dispatch(self._queue), name="agent-run-notification-handlers"
            ),
        ]

    async def stop(self) -> None:
        tasks, self._tasks = self._tasks, []
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.listening.clear()

    async def _listen(self) -> None:
        # NullPool keeps this connection outside the shared pools and closes it on release.
        engine = create_async_engine(
            self._database_url or settings.DATABASE_URL, poolclass=NullPool
        )
        try:
            while True:
                try:
                    async with engine.connect() as connection:
                        raw = await connection.get_raw_connection()
                        await self._hold(raw.driver_connection)
                except Exception:
                    logger.warning("Agent run notification connection lost", exc_info=True)
                self.listening.clear()
                delay = _RECONNECT_DELAYS_SECONDS[
                    min(self._failures, len(_RECONNECT_DELAYS_SECONDS) - 1)
                ]
                self._failures += 1
                await asyncio.sleep(delay)
        finally:
            await engine.dispose()

    async def _hold(self, connection: Connection) -> None:
        lost = asyncio.Event()
        connection.add_termination_listener(lambda _connection: lost.set())
        for channel in self._handlers:
            await connection.add_listener(channel, self._receive)
        self._failures = 0
        self.listening.set()
        while True:
            try:
                await asyncio.wait_for(lost.wait(), timeout=_KEEPALIVE_SECONDS)
            except TimeoutError:
                # An idle socket can die without a termination callback.
                async with asyncio.timeout(_KEEPALIVE_TIMEOUT_SECONDS):
                    await connection.execute("SELECT 1")
            else:
                raise ConnectionError("Notification connection closed")

    def _receive(self, _connection: Connection, _pid: int, channel: str, payload: str) -> None:
        if self._queue is None:
            return
        try:
            self._queue.put_nowait((channel, payload))
        except asyncio.QueueFull:
            logger.warning("Dropped an agent run notification", extra={"channel": channel})

    async def _dispatch(self, queue: asyncio.Queue[tuple[str, str]]) -> None:
        while True:
            channel, payload = await queue.get()
            try:
                await self._handlers[channel](payload)
            except Exception:
                logger.exception(
                    "Agent run notification handler failed", extra={"channel": channel}
                )


run_notifications = RunNotificationListener({CANCEL_CHANNEL: stop_cancelled_local_run})
