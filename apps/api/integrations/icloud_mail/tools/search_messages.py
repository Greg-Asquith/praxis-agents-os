# apps/api/integrations/icloud_mail/tools/search_messages.py

"""Search iCloud Mail runtime tool."""

from datetime import date
from typing import Annotated, Any

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EGRESS_PROVIDER_QUERY,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.agents.runtime.untrusted import untrusted_content_text
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.context.fan_out import run_context_fan_out
from services.integrations.context.results import serialize_fan_out_results
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)

from ..operations.search_messages import SearchFilters, search_messages
from ..references import ICloudMailMessageReference
from .schemas import SearchOutput
from .utils import ICLOUD_MAIL_BINDING, RESULTS_FIELD, icloud_mail_client

# iCloud matched nothing for a one-letter term in step 0.
type SearchTerm = Annotated[str | None, Field(min_length=2, max_length=200)]


async def icloud_mail_search_messages(
    ctx: RunContext[RuntimeDeps],
    folder: Annotated[
        str, Field(min_length=1, max_length=500, description="Folder name from list folders.")
    ] = "INBOX",
    sender: Annotated[
        SearchTerm, Field(description="Part of the sender's name or address.")
    ] = None,
    recipient: Annotated[SearchTerm, Field(description="Part of a To address or name.")] = None,
    subject: Annotated[SearchTerm, Field(description="Part of the subject.")] = None,
    text: Annotated[SearchTerm, Field(description="Words in the headers or body.")] = None,
    since: Annotated[date | None, Field(description="Received on or after this date.")] = None,
    before: Annotated[date | None, Field(description="Received before this date.")] = None,
    unread_only: bool = False,
    before_uid: Annotated[
        int | None,
        Field(ge=1, description="next_before_uid from an earlier page, to get older messages."),
    ] = None,
    limit: Annotated[int, Field(ge=1, le=25, description="Maximum messages to return.")] = 10,
) -> dict[str, Any]:
    filters = SearchFilters(sender, recipient, subject, text, since, before, unread_only)
    if sum(not value.isascii() for _key, value in filters.terms()) > 1:
        raise ModelRetry("Use at most one search term with non-ASCII characters.")

    async def operation(entry: ResolvedContextEntry) -> Any:
        async def execute() -> IntegrationAuditOutcome:
            client = await icloud_mail_client(ctx, entry)
            result = await search_messages(
                client, folder=folder, filters=filters, before_uid=before_uid, limit=limit
            )
            messages = [
                _with_reference(entry, result["folder"], result["uidvalidity"], message)
                for message in result["messages"]
            ]
            return IntegrationAuditOutcome(
                {
                    "folder": result["folder"],
                    "messages": messages,
                    "count": len(messages),
                    "next_before_uid": result["next_before_uid"],
                }
            )

        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="icloud_mail_search_messages",
            operation="search_messages",
            execute=execute,
        )

    results = await run_context_fan_out(ctx, binding=ICLOUD_MAIL_BINDING, operation=operation)
    return {"results": serialize_fan_out_results(results)}


def _with_reference(
    entry: ResolvedContextEntry, folder: str, uidvalidity: int, message: dict[str, Any]
) -> dict[str, Any]:
    summary = {key: value for key, value in message.items() if key != "uid"}
    subject = untrusted_content_text(message["subject"]) or "(no subject)"
    sender = untrusted_content_text(message["sender"]["address"])
    date_text = message["received_at"]
    summary["reference"] = ICloudMailMessageReference(
        mailbox_id=entry.external_id,
        folder=folder,
        uidvalidity=uidvalidity,
        uid=message["uid"],
        label=subject[:500],
        description=" · ".join(value for value in (sender, date_text) if value) or None,
        scope_label=entry.display_name,
        sender=sender[:500] or None,
        date=date_text,
    )
    return summary


DEFINITION = RuntimeToolDefinition(
    name="icloud_mail_search_messages",
    function=icloud_mail_search_messages,
    description=(
        "Searches one folder (the inbox by default) in each selected iCloud Mail mailbox, newest "
        "first. Text filters match part of a word, case-insensitively. Returns up to 25 messages "
        "without bodies; pass next_before_uid as before_uid for older ones. Never marks mail read."
    ),
    provider="icloud_mail",
    label="Search iCloud Mail",
    code_eligible=True,
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    takes_ctx=True,
    timeout=60,
    output_model=SearchOutput,
    integration_binding=ICLOUD_MAIL_BINDING,
    presentation=ToolPresentation(
        icon="icloud_mail",
        running_label="Searching iCloud Mail",
        completed_label="Searched iCloud Mail",
        failed_label="Couldn't Search iCloud Mail",
        arg_fields=(
            ToolFieldPresentation(key="text", label="Search", editable=True),
            ToolFieldPresentation(key="sender", label="From", editable=True),
            ToolFieldPresentation(key="subject", label="Subject", editable=True, secondary=True),
            ToolFieldPresentation(key="recipient", label="To", editable=True, secondary=True),
            ToolFieldPresentation(key="folder", label="Folder", editable=True, secondary=True),
            ToolFieldPresentation(
                key="unread_only",
                label="Unread Only",
                format="boolean",
                editable=True,
                secondary=True,
            ),
            ToolFieldPresentation(
                key="limit",
                label="Maximum Messages",
                format="number",
                editable=True,
                secondary=True,
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
