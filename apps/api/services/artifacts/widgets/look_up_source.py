# apps/api/services/artifacts/widgets/look_up_source.py

"""Reads one source of an Artifact with the values the Artifact passed."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from core.rate_limiting import rate_limiter
from services.agents.runtime.tools.contract import TOOL_EGRESS_ARBITRARY_URL
from services.artifacts.widgets.read_source import authorize_source, read_source
from services.artifacts.widgets.schemas import WidgetDataRead, WidgetSource
from services.integrations.account_reads.domain import (
    AccountReader,
    AccountReadFailedError,
    AccountReadRefusedError,
)

# A person acts a few times a minute. A script that asks on its own reaches this quickly.
LOOKUPS_PER_MINUTE = 20


async def look_up_source(
    db: AsyncSession, *, reader: AccountReader, source: WidgetSource, args: dict[str, Any]
) -> WidgetDataRead:
    """Reads as the person looking, on every call. A lookup has no saved answer.

    Implements "Lookups" in docs/architecture/artifacts-that-use-tools.md. Ends the caller's
    transaction before the provider is called.
    """
    try:
        read = await authorize_source(db, reader=reader, source=source)
    except AccountReadRefusedError as exc:
        return WidgetDataRead(problem=exc.reason)
    # An Artifact that holds private data could send it to an address of its choosing.
    if read.definition.egress == TOOL_EGRESS_ARBITRARY_URL:
        return WidgetDataRead(problem="tool_off")
    await db.commit()
    limit = await rate_limiter.check_rate_limit(
        ip="0.0.0.0",  # noqa: S104 - documented sentinel for a person's subject key
        endpoint=f"widget_data:{reader.workspace.id}:{reader.user.id}",
        limit_type="artifact_lookups",
        custom_limit=LOOKUPS_PER_MINUTE,
        custom_window=60,
    )
    if not limit.allowed:
        return WidgetDataRead(problem="lookup_limit")
    try:
        data = await read_source(read, args=args)
    except (AccountReadFailedError, AccountReadRefusedError) as exc:
        return WidgetDataRead(problem=exc.reason)
    return WidgetDataRead(data=data, saved_at=datetime.now(UTC))
