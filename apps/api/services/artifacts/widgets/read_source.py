# apps/api/services/artifacts/widgets/read_source.py

"""Makes one counted, size-checked read of an account for a widget."""

from collections.abc import Mapping
from typing import Any

from core.rate_limiting import rate_limiter
from core.settings import settings
from services.artifacts.widgets.utils import clean_widget_data, widget_data_bytes
from services.integrations.account_reads.domain import (
    AccountReadFailedError,
    AuthorizedAccountRead,
)
from services.integrations.account_reads.read_account import read_account


async def read_source(read: AuthorizedAccountRead, *, args: Mapping[str, Any]) -> Any:
    """Returns data that is ready to save or show.

    Raises:
        AccountReadFailedError: At the person's daily limit, or when the read fails.
    """
    reader = read.reader
    # Commits on its own before the provider is called, so a read that fails still counts.
    limit = await rate_limiter.check_rate_limit(
        ip="0.0.0.0",  # noqa: S104 - documented sentinel for a person's subject key
        endpoint=f"widget_data:{reader.workspace.id}:{reader.user.id}",
        limit_type="widget_data_reads",
        custom_limit=settings.WIDGET_DATA_DAILY_READ_LIMIT,
        custom_window=86_400,
    )
    if not limit.allowed:
        raise AccountReadFailedError(
            "daily_limit", "This person's widgets have used up their reads for today."
        )
    data = clean_widget_data(await read_account(read, args=args))
    if widget_data_bytes(data) > settings.WIDGET_DATA_MAX_BYTES:
        raise AccountReadFailedError(
            "too_large",
            f"The answer is over the limit of {settings.WIDGET_DATA_MAX_BYTES:,} bytes. "
            "Ask for fewer rows or fields, or a shorter period.",
        )
    return data
