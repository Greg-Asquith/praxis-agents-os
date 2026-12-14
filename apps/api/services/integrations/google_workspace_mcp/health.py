# apps/api/services/integrations/google_workspace_mcp/health.py

"""Connection health for Google Workspace MCP providers, cached per connection."""

from collections import OrderedDict
from collections.abc import Awaitable, Callable
from time import monotonic

from core.exceptions.integration import IntegrationError
from services.integrations.mcp import McpClient

from .errors import GOOGLE_RECOVERY_CODES

HEALTH_CHECK_INTERVAL_SECONDS = 3_600.0
# A recovery code is rechecked sooner, so a finished fix shows on the next try.
RECOVERY_RECHECK_SECONDS = 300.0
_MAX_CACHED_CONNECTIONS = 4_096

# Process-local: connection key to (checked at, recovery code or None).
_checked: OrderedDict[str, tuple[float, str | None]] = OrderedDict()


async def check_google_connection(
    client: McpClient, cheapest_read: Callable[[], Awaitable[object]], *, connection_key: str
) -> str | None:
    """Returns a recovery code when the connection can't use the product, else None.

    Runs `server/discover` and the product's cheapest read. Both count toward the daily cap,
    so each process keeps a healthy answer for an hour and a recovery code for five
    minutes. A failure without a recovery code, such as a revoked grant, raises.
    """
    cached = _checked.get(connection_key)
    now = monotonic()
    if cached is not None:
        checked_at, code = cached
        lifetime = HEALTH_CHECK_INTERVAL_SECONDS if code is None else RECOVERY_RECHECK_SECONDS
        if now - checked_at < lifetime:
            return code
    try:
        await client.discover()
        await cheapest_read()
        code = None
    except IntegrationError as exc:
        if exc.error_code not in GOOGLE_RECOVERY_CODES:
            raise
        code = exc.error_code
    _checked[connection_key] = (now, code)
    _checked.move_to_end(connection_key)
    while len(_checked) > _MAX_CACHED_CONNECTIONS:
        _checked.popitem(last=False)
    return code
