# apps/api/integrations/google_drive/sheets/tools/utils.py

"""Spreadsheet links, and the account a read goes to."""

import re
from collections.abc import Awaitable, Callable
from typing import Annotated, Any
from urllib.parse import parse_qs, urlsplit

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import ToolFieldPresentation
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.context.results import serialize_fan_out_results
from services.integrations.context.targeted import run_context_scope
from services.integrations.mcp import McpClient
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)

from ...tools.utils import DRIVE_BINDING
from ..client import sheets_client_for_principal

SPREADSHEET_FIELD = ToolFieldPresentation(key="spreadsheet", label="Spreadsheet", format="text")
ACCOUNT_FIELD = ToolFieldPresentation(key="account", label="Account", secondary=True)
SpreadsheetArg = Annotated[
    str,
    Field(
        min_length=1,
        max_length=2_000,
        description="A Google Sheets link (docs.google.com/spreadsheets/d/...) or its ID.",
    ),
]
AccountArg = Annotated[
    str | None,
    Field(
        max_length=320,
        description="The Google account's email address. Needed only when several are selected.",
    ),
]
_SPREADSHEET_ID = re.compile(r"[A-Za-z0-9_-]{20,128}")
_SPREADSHEET_PATH = re.compile(r"/spreadsheets(?:/u/\d{1,2})?/d/([A-Za-z0-9_-]{20,128})(?:/.*)?")
_GID = re.compile(r"\d{1,10}")
_LINK_HELP = "Use a Google Sheets link from docs.google.com or the spreadsheet's ID."


def spreadsheet_target(value: str) -> tuple[str, int | None]:
    """Returns the spreadsheet ID from a link or ID, and the sheet a link's `gid` names."""
    text = value.strip()
    if _SPREADSHEET_ID.fullmatch(text):
        return text, None
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        raise ModelRetry(_LINK_HELP) from None
    match = _SPREADSHEET_PATH.fullmatch(parts.path)
    if (
        parts.scheme != "https"
        or parts.hostname != "docs.google.com"
        or parts.username
        or port is not None
        or match is None
    ):
        raise ModelRetry(_LINK_HELP)
    gid = (parse_qs(parts.fragment).get("gid") or parse_qs(parts.query).get("gid") or [""])[0]
    return match.group(1), int(gid) if _GID.fullmatch(gid) else None


def sheets_entry(deps: RuntimeDeps, account: str | None) -> ResolvedContextEntry:
    """Returns the one selected account a read goes to, before any request."""
    active = deps.active_context
    entries = active.compatible_entries(DRIVE_BINDING) if active else ()
    wanted = account.strip().lower() if account else None
    matching = [entry for entry in entries if wanted is None or entry.external_id == wanted]
    if len(matching) == 1:
        return matching[0]
    if not entries:
        raise ModelRetry("Select a Google Drive account before reading spreadsheets.")
    names = ", ".join(sorted(entry.external_id for entry in entries))
    if wanted is not None:
        raise ModelRetry(f"That Google Drive account isn't selected. Selected accounts: {names}.")
    raise ModelRetry(f"Several Google Drive accounts are selected. Set account to one of: {names}.")


async def run_sheets_read(
    ctx: RunContext[RuntimeDeps],
    *,
    account: str | None,
    tool_name: str,
    operation: str,
    spreadsheet_id: str,
    read: Callable[[McpClient], Awaitable[dict[str, Any]]],
) -> dict:
    """Runs one audited read on the chosen account and returns the fan-out result."""
    entry = sheets_entry(ctx.deps, account)

    async def scoped(scoped_entry: ResolvedContextEntry):
        async def execute():
            client = sheets_client_for_principal(
                ctx.deps.db, actor=ctx.deps.user, workspace=ctx.deps.workspace, entry=scoped_entry
            )
            return IntegrationAuditOutcome(await read(client), external_ref=spreadsheet_id)

        return await run_audited_integration_operation(
            ctx, scoped_entry, tool_name=tool_name, operation=operation, execute=execute
        )

    results = await run_context_scope(
        ctx, binding=DRIVE_BINDING, provider_scope_id=entry.external_id, operation=scoped
    )
    return {"results": serialize_fan_out_results(results)}
