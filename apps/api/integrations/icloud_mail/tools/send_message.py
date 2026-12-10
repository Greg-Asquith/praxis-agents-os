# apps/api/integrations/icloud_mail/tools/send_message.py

"""Send iCloud Mail through the shared approval and audit runtime."""

from typing import Annotated

from pydantic import Field
from pydantic_ai import RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_SCOPE_EXTERNAL,
    TOOL_EFFECT_WRITE,
    TOOL_EGRESS_EXTERNAL_WRITE,
    TOOL_POLICY_APPROVAL,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.email_suppressions import flag_suppressed_recipients
from services.integrations.context.results import serialize_fan_out_results
from services.integrations.context.targeted import run_context_scope
from services.integrations.operations import run_audited_integration_operation
from services.integrations.write_lifecycle import PreparedIntegrationWrite

from ..operations.send_message import OutgoingMail
from .mutations import SendMessageInput
from .schemas import WriteOutput
from .utils import RESULTS_FIELD, icloud_mail_client
from .writes import (
    ICLOUD_MAIL_WRITE_BINDING,
    MailWriteCallbacks,
    MailWriteState,
    mailbox_entry,
    outgoing_message_id,
    parse_input,
    pending_write_detail,
    send_and_file,
)

type AddressList = Annotated[list[str], Field(max_length=100)]


def _validate_args(ctx: RunContext[RuntimeDeps], **args) -> None:
    parse_input(SendMessageInput, args)
    mailbox_entry(ctx.deps)


async def icloud_mail_send_message(
    ctx: RunContext[RuntimeDeps],
    to: Annotated[AddressList, Field(min_length=1, description="Recipient email addresses.")],
    subject: Annotated[str, Field(min_length=1, max_length=998)],
    body_html: Annotated[
        str,
        Field(
            max_length=50_000,
            description=(
                "HTML email body. Use simple, inline-styled HTML (paragraphs, headings, lists, "
                "tables, links). A plain-text alternative is derived automatically."
            ),
        ),
    ],
    cc: AddressList | None = None,
    bcc: AddressList | None = None,
) -> dict:
    args = parse_input(
        SendMessageInput,
        {"to": to, "subject": subject, "body_html": body_html, "cc": cc, "bcc": bcc},
    )
    entry = mailbox_entry(ctx.deps)
    state = MailWriteState(action="send", message_id=outgoing_message_id(ctx, entry.external_id))
    mail = OutgoingMail(
        to=args.to,
        subject=args.subject,
        body_html=args.body_html,
        cc=args.cc or [],
        bcc=args.bcc or [],
    )

    async def operation(entry):
        async def prepare() -> PreparedIntegrationWrite:
            client = await icloud_mail_client(ctx, entry)
            pending = pending_write_detail(
                entry,
                state,
                fields={
                    "recipient_count": len(mail.to),
                    "cc_count": len(mail.cc),
                    "bcc_count": len(mail.bcc),
                },
            )

            async def mutate() -> None:
                await send_and_file(
                    ctx,
                    client,
                    mail,
                    sender=entry.external_id,
                    state=state,
                    operation="send_message",
                )

            return PreparedIntegrationWrite(pending, mutate)

        callbacks = MailWriteCallbacks(state, prepare)
        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="icloud_mail_send_message",
            operation="send_message",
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
    values = parse_input(SendMessageInput, args).model_dump(mode="json")
    values["cc"] = values["cc"] or []
    values["bcc"] = values["bcc"] or []
    return await flag_suppressed_recipients(
        deps.db, workspace_id=deps.workspace.id, display_args=values
    )


DEFINITION = RuntimeToolDefinition(
    name="icloud_mail_send_message",
    function=icloud_mail_send_message,
    description=(
        "Sends a new HTML email from the selected iCloud Mail mailbox. To answer a message, use "
        "icloud_mail_reply_to_message so the reply stays in its conversation."
    ),
    provider="icloud_mail",
    label="Send iCloud Mail",
    code_eligible=True,
    effect=TOOL_EFFECT_WRITE,
    effect_scope=TOOL_EFFECT_SCOPE_EXTERNAL,
    egress=TOOL_EGRESS_EXTERNAL_WRITE,
    default_policy=TOOL_POLICY_APPROVAL,
    supports_auto=False,
    supports_approval=True,
    takes_ctx=True,
    args_validator=_validate_args,
    timeout=90,
    output_model=WriteOutput,
    integration_binding=ICLOUD_MAIL_WRITE_BINDING,
    approval_display_args=_display_args,
    approval_input_model=SendMessageInput,
    presentation=ToolPresentation(
        icon="icloud_mail",
        running_label="Sending iCloud Mail",
        completed_label="Sent iCloud Mail",
        failed_label="Couldn't Send iCloud Mail",
        approval_title="Send iCloud Mail",
        approval_prompt="The agent wants to send this email from your iCloud Mail.",
        approve_label="Approve & Send",
        arg_fields=(
            ToolFieldPresentation(key="to", label="To", format="list", editable=True),
            ToolFieldPresentation(key="subject", label="Subject", editable=True),
            ToolFieldPresentation(key="body_html", label="Message", format="html", editable=True),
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
