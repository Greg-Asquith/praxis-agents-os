# apps/api/services/artifacts/widgets/read_source.py

"""Makes one counted, size-checked read for a widget or an Artifact."""

from collections.abc import Mapping
from typing import Any

from core.rate_limiting import rate_limiter
from core.settings import settings
from services.artifacts.widgets.run_artifact_call import run_artifact_call
from services.artifacts.widgets.utils import clean_widget_data, widget_data_bytes
from services.integrations.account_reads.domain import (
    AccountReadFailedError,
    AuthorizedAccountRead,
    AuthorizedRunRead,
)
from services.integrations.account_reads.read_account import read_account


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
