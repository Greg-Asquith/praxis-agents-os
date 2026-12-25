# apps/api/services/integrations/account_reads/session.py

"""A database session that holds no transaction while a provider answers."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

from sqlalchemy.engine import Result
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_async_db_session_factory, set_session_tenant_context


class _StatementSession(AsyncSession):
    """Ends the transaction after each statement, so its connection goes back to the pool.

    A tool looks up its credential just before each provider request and never says when it
    is done with the database.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Tools can send provider requests side by side, and each one looks up the credential.
        self._statement_lock = asyncio.Lock()

    async def execute(self, *args: Any, **kwargs: Any) -> Result[Any]:
        async with self._statement_lock:
            # Holds every row already, so it can be read after the connection goes back.
            result = await super().execute(*args, **kwargs)
            await self.commit()
        return result

    async def scalar(self, *args: Any, **kwargs: Any) -> Any:
        return (await self.execute(*args, **kwargs)).scalar()

    async def get(self, *args: Any, **kwargs: Any) -> Any:
        async with self._statement_lock:
            row = await super().get(*args, **kwargs)
            await self.commit()
        return row


@asynccontextmanager
async def account_read_session(*, workspace_id: UUID, user_id: UUID) -> AsyncIterator[AsyncSession]:
    """Opens a read's own session, under the same row-level security as a request."""
    async with _StatementSession(**get_async_db_session_factory().kw) as db:
        await set_session_tenant_context(db, workspace_id=workspace_id, user_id=user_id)
        yield db
