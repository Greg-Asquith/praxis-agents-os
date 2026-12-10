# apps/api/integrations/icloud_mail/tools/edit_draft.py

"""Change a saved iCloud Mail draft through the shared approval and audit runtime."""

from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated

from pydantic import Field
from pydantic_ai import RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_SCOPE_EXTERNAL,
    TOOL_EFFECT_WRITE,
    TOOL_EGRESS_EXTERNAL_WRITE,
    TOOL_POLICY_AUTO,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.integrations.context.results import serialize_fan_out_results
from services.integrations.context.targeted import run_context_scope
from services.integrations.operations import run_audited_integration_operation
from services.integrations.write_lifecycle import PreparedIntegrationWrite

from ..operations.save_draft import read_draft, save_draft
from ..operations.send_message import build_message
from ..references import ICloudMailMessageReference
from .mutations import EditDraftInput
from .schemas import WriteOutput
from .utils import RESULTS_FIELD, client_for_entry
from .writes import (
    ICLOUD_MAIL_WRITE_BINDING,
    MailWriteCallbacks,
    MailWriteState,
    draft_reference,
    mailbox_entry,
    outgoing_message_id,
    parse_input,
    pending_write_detail,
)

type AddressList = Annotated[list[str], Field(max_length=100)]


def _validate_args(ctx: RunContext[RuntimeDeps], **args) -> None:
    mailbox_entry(ctx.deps, parse_input(EditDraftInput, args).draft)


async def icloud_mail_edit_draft(
    ctx: RunContext[RuntimeDeps],
    draft: Annotated[
        ICloudMailMessageReference,
        Field(description="Draft to change, from icloud_mail_create_draft or a Drafts search."),
    ],
    to: Annotated[
        AddressList | None, Field(description="New recipients. Leave out to keep the draft's.")
    ] = None,
    subject: Annotated[str | None, Field(min_length=1, max_length=998)] = None,
    body_html: Annotated[
        str | None,
        Field(max_length=50_000, description="New HTML body, replacing the whole message."),
    ] = None,
    cc: AddressList | None = None,
    bcc: AddressList | None = None,
) -> dict:
    args = parse_input(
        EditDraftInput,
        {
            "draft": draft,
            "to": to,
            "subject": subject,
            "body_html": body_html,
            "cc": cc,
            "bcc": bcc,
        },
    )
    entry = mailbox_entry(ctx.deps, args.draft)
    state = MailWriteState(
        action="edit_draft", message_id=outgoing_message_id(ctx, entry.external_id)
    )
    reference = args.draft

    async def operation(entry):
        async def prepare() -> PreparedIntegrationWrite:
            client = await client_for_entry(ctx.deps, entry)
            current = await read_draft(
                client,
                folder=reference.folder,
                uidvalidity=reference.uidvalidity,
                uid=reference.uid,
            )
            mail = replace(current, **args.changes)
            pending = pending_write_detail(
                entry,
                state,
                fields={
                    "recipient_count": len(mail.to),
                    "cc_count": len(mail.cc),
                    "bcc_count": len(mail.bcc),
                    "changed": sorted(args.changes),
                },
            )

            async def mutate() -> None:
                now = datetime.now(UTC)
                message = build_message(
                    mail,
                    sender=entry.external_id,
                    message_id=state.message_id,
                    now=now,
                    keep_bcc=True,
                )
                saved = await save_draft(
                    client,
                    "edit_draft",
                    message,
                    saved_at=now,
                    replaces=(reference.uidvalidity, reference.uid),
                )
                state.draft = draft_reference(entry, saved)

            return PreparedIntegrationWrite(pending, mutate)

        callbacks = MailWriteCallbacks(state, prepare)
        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="icloud_mail_edit_draft",
            operation="edit_draft",
            execute=callbacks.execute,
            prepare_pending_operation=callbacks.prepare,
        )

    results = await run_context_scope(
        ctx,
        binding=ICLOUD_MAIL_WRITE_BINDING,
        provider_scope_id=entry.external_id,
        operation=operation,
    )
    return {"results": serialize_fan_out_results(results)}


async def _display_args(deps: RuntimeDeps, args: dict) -> dict:
    """Shows the whole draft as it will be saved: the changes over what Drafts holds now."""
    parsed = parse_input(EditDraftInput, args)
    entry = mailbox_entry(deps, parsed.draft)
    reference = parsed.draft
    current = await read_draft(
        await client_for_entry(deps, entry),
        folder=reference.folder,
        uidvalidity=reference.uidvalidity,
        uid=reference.uid,
    )
    mail = replace(current, **parsed.changes)
    return parsed.model_dump(mode="json") | {
        "to": mail.to,
        "cc": mail.cc,
        "bcc": mail.bcc,
        "subject": mail.subject,
        "body_html": mail.body_html,
    }


DEFINITION = RuntimeToolDefinition(
    name="icloud_mail_edit_draft",
    function=icloud_mail_edit_draft,
    description=(
        "Changes a draft saved in the selected iCloud Mail mailbox's Drafts folder without "
        "sending it. Give only the parts to change; the rest stay as they are. A draft with "
        "attachments can't be changed here. The result carries a new reference to the draft."
    ),
    provider="icloud_mail",
    label="Edit iCloud Mail Draft",
    code_eligible=True,
    effect=TOOL_EFFECT_WRITE,
    effect_scope=TOOL_EFFECT_SCOPE_EXTERNAL,
    egress=TOOL_EGRESS_EXTERNAL_WRITE,
    default_policy=TOOL_POLICY_AUTO,
    supports_auto=True,
    supports_approval=True,
    takes_ctx=True,
    args_validator=_validate_args,
    timeout=90,
    output_model=WriteOutput,
    integration_binding=ICLOUD_MAIL_WRITE_BINDING,
    approval_display_args=_display_args,
    approval_input_model=EditDraftInput,
    presentation=ToolPresentation(
        icon="icloud_mail",
        running_label="Saving iCloud Mail draft",
        completed_label="Saved iCloud Mail draft",
        failed_label="Couldn't Save iCloud Mail Draft",
        approval_title="Edit iCloud Mail Draft",
        approval_prompt="The agent wants to change this draft in your iCloud Mail. Nothing is sent.",
        approve_label="Approve & Save",
        arg_fields=(
            ToolFieldPresentation(
                key="draft", label="Draft", format="entity", entity_kind="icloud_mail_message"
            ),
            ToolFieldPresentation(
                key="to", label="To", format="list", editable=True, secondary=True
            ),
            ToolFieldPresentation(key="subject", label="Subject", editable=True, secondary=True),
            ToolFieldPresentation(
                key="body_html", label="Message", format="html", editable=True, secondary=True
            ),
            ToolFieldPresentation(
                key="cc", label="Cc", format="list", editable=True, secondary=True
            ),
            ToolFieldPresentation(
                key="bcc", label="Bcc", format="list", editable=True, secondary=True
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
