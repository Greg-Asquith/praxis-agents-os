# apps/api/services/artifacts/widgets/read_source.py

"""Makes one counted, size-checked read for a widget or an Artifact."""

from collections.abc import Mapping
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from core.rate_limiting import rate_limiter
from core.settings import settings
from services.artifacts.widgets.run_artifact_call import run_artifact_call
from services.artifacts.widgets.schemas import WidgetSource
from services.artifacts.widgets.utils import clean_widget_data, widget_data_bytes
from services.integrations.account_reads.authorize_account_read import (
    allowed_read_tool,
    authorize_account_read,
)
from services.integrations.account_reads.domain import (
    AccountReader,
    AccountReadFailedError,
    AuthorizedAccountRead,
    AuthorizedRunRead,
)
from services.integrations.account_reads.read_account import read_account


async def authorize_source(
    db: AsyncSession, *, reader: AccountReader, source: WidgetSource
) -> AuthorizedAccountRead | AuthorizedRunRead:
    """Returns permission for this person to read a saved source now.

    Raises:
        AccountReadRefusedError: When the person, the agent, or the workspace rules the read out.
    """
    if source.account is None:
        tool = await allowed_read_tool(
            db, reader=reader, tool_name=source.tool_name, through_run=True
        )
        return AuthorizedRunRead(reader=reader, definition=tool)
    return await authorize_account_read(
        db,
        reader=reader,
        tool_name=source.tool_name,
        integration_resource_id=source.account.integration_resource_id,
    )


async def read_source(
    read: AuthorizedAccountRead | AuthorizedRunRead, *, args: Mapping[str, Any]
) -> Any:
    """Returns data that is ready to save or show.

    Reads a connected account directly, and anything else through an Artifact run.

    Raises:
        AccountReadRefusedError: When a read through a run asks for approval.
        AccountReadFailedError: At the person's daily limit, or when the read fails.
    """
    reader = read.reader
    limits = [("widget_data_reads", settings.WIDGET_DATA_DAILY_READ_LIMIT)]
    if read.definition.run_read == "metered":
        limits.append(("widget_data_metered_reads", settings.WIDGET_DATA_DAILY_METERED_READ_LIMIT))
    for limit_type, most in limits:
        # Commits on its own before the provider is called, so a read that fails still counts.
        limit = await rate_limiter.check_rate_limit(
            ip="0.0.0.0",  # noqa: S104 - documented sentinel for a person's subject key
            endpoint=f"widget_data:{reader.workspace.id}:{reader.user.id}",
            limit_type=limit_type,
            custom_limit=most,
            custom_window=86_400,
        )
        if not limit.allowed:
            raise AccountReadFailedError(
                "daily_limit", "This person has used up their reads of this kind for today."
            )
    if isinstance(read, AuthorizedRunRead):
        data = clean_widget_data(await run_artifact_call(read, args=args))
    else:
        data = clean_widget_data(await read_account(read, args=args))
    if widget_data_bytes(data) > settings.WIDGET_DATA_MAX_BYTES:
        raise AccountReadFailedError(
            "too_large",
            f"The answer is over the limit of {settings.WIDGET_DATA_MAX_BYTES:,} bytes. "
            "Ask for fewer rows or fields, or a shorter period.",
        )
    return data
