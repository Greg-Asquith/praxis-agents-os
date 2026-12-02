# apps/api/tests/services/agents/runtime/test_run_notifications.py

"""The run notification listener's own connection lifecycle."""

import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from services.agents.runtime import run_notifications as module
from services.agents.runtime.run_notifications import RunNotificationListener
from tests.support.database import make_async_test_database_url

pytestmark = pytest.mark.asyncio


async def test_listener_reconnects_after_its_connection_is_terminated(
    migrated_test_database, monkeypatch
):
    monkeypatch.setattr(module, "_RECONNECT_DELAYS_SECONDS", (0,))
    database_url = make_async_test_database_url(migrated_test_database)
    channel = f"test_{uuid4().hex}"
    received: asyncio.Queue[str] = asyncio.Queue()

    async def record(payload: str) -> None:
        received.put_nowait(payload)

    listener = RunNotificationListener({channel: record}, database_url=database_url)
    connections = asyncio.Queue()
    hold = listener._hold

    async def hold_and_report(connection):
        connections.put_nowait(connection)
        await hold(connection)

    monkeypatch.setattr(listener, "_hold", hold_and_report)
    engine = create_async_engine(database_url, poolclass=NullPool)
    listener.start()
    try:
        first = await asyncio.wait_for(connections.get(), timeout=30)
        async with engine.begin() as connection:
            await connection.execute(
                text("SELECT pg_terminate_backend(:pid)"), {"pid": first.get_server_pid()}
            )
        second = await asyncio.wait_for(connections.get(), timeout=30)
        await asyncio.wait_for(listener.listening.wait(), timeout=30)
        assert second is not first

        async with engine.begin() as connection:
            await connection.execute(
                text("SELECT pg_notify(:channel, 'after-reconnect')"), {"channel": channel}
            )
        assert await asyncio.wait_for(received.get(), timeout=30) == "after-reconnect"
    finally:
        await listener.stop()
        await engine.dispose()
