# apps/api/services/integrations/account_reads/authorize_account_read.py

"""Checks that an agent's saved source can be read now, by this person, on this account."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from services.integrations.account_reads.domain import AccountReader, AuthorizedAccountRead
from services.integrations.account_reads.utils import allowed_read_tool, usable_account


async def authorize_account_read(
    db: AsyncSession, *, reader: AccountReader, tool_name: str, integration_resource_id: UUID
) -> AuthorizedAccountRead:
    """Implements checks 4 to 6 of docs/architecture/account-reads-without-a-run.md.

    Raises:
        AccountReadRefusedError: On the first check that fails.
    """
    definition = await allowed_read_tool(db, reader=reader, tool_name=tool_name)
    entry = await usable_account(
        db,
        reader=reader,
        definition=definition,
        integration_resource_id=integration_resource_id,
    )
    return AuthorizedAccountRead(reader=reader, definition=definition, entry=entry)
