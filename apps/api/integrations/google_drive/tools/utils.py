# apps/api/integrations/google_drive/tools/utils.py

"""Google Drive context binding, credentials, and result bounds."""

from pydantic_ai import ModelRetry
from pydantic_core import to_json

from services.agents.runtime.tools.contract import IntegrationToolBinding, ToolFieldPresentation
from services.integrations.context.results import serialize_fan_out_results
from services.integrations.mcp import McpClient

from ..client import MAX_REPLY_BYTES, drive_client_for_principal
from ..settings import google_drive_settings

DRIVE_BINDING = IntegrationToolBinding(
    provider_keys=frozenset({"google_drive"}),
    resource_types=frozenset({"google_drive_account"}),
)
RESULTS_FIELD = (ToolFieldPresentation(key="results", label="Accounts", format="list"),)
MAX_RESULT_BYTES = 768 * 1024


def drive_client(ctx, entry, *, max_response_bytes: int = MAX_REPLY_BYTES) -> McpClient:
    return drive_client_for_principal(
        ctx.deps.db,
        actor=ctx.deps.user,
        workspace=ctx.deps.workspace,
        entry=entry,
        max_response_bytes=max_response_bytes,
    )


def bounded_output(results) -> dict:
    output = {"results": serialize_fan_out_results(results)}
    if len(to_json(output)) > MAX_RESULT_BYTES:
        raise ModelRetry("Google Drive returned too much data. Ask for fewer files.")
    return output


def google_drive_available() -> bool:
    return bool(google_drive_settings.GOOGLE_DRIVE_OAUTH_CLIENT_ID.strip())
