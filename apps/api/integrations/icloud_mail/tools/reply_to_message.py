# apps/api/integrations/icloud_mail/tools/reply_to_message.py

"""Reply in iCloud Mail through the shared approval and audit runtime."""

from typing import Annotated

from pydantic import Field
from pydantic_ai import ModelRetry, RunContext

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
from services.integrations.approved_display_args import approved_display_args
from services.integrations.context.results import serialize_fan_out_results
from services.integrations.context.targeted import run_context_scope
from services.integrations.operations import run_audited_integration_operation
from services.integrations.write_lifecycle import PreparedIntegrationWrite

from ..operations.send_message import (
    OutgoingMail,
    read_original,
    reply_recipients,
    reply_subject,
    reply_threading,
)
from ..references import ICloudMailMessageReference
from .mutations import ReplyInput
from .schemas import WriteOutput
from .utils import RESULTS_FIELD, AddressList, client_for_entry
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


def _validate_args(ctx: RunContext[RuntimeDeps], **args) -> None:
    mailbox_entry(ctx.deps, parse_input(ReplyInput, args).message)


async def icloud_mail_reply_to_message(
    ctx: RunContext[RuntimeDeps],
    message: Annotated[
        ICloudMailMessageReference, Field(description="Message to reply to, from search.")
    ],
    body_html: Annotated[
        str,
        Field(
            max_length=50_000,
            description="HTML reply body. A plain-text alternative is derived automatically.",
        ),
    ],
    # Required so the approval always holds a value to compare with the one reviewed.
    reply_all: Annotated[
        bool, Field(description="Also reply to everyone else the message was sent to.")
    ],
    to: Annotated[
        AddressList | None,
        Field(description="Leave out to reply to the sender, as most replies should."),
    ] = None,
    cc: Annotated[
        AddressList | None,
        Field(description="Leave out to copy the original's other recipients with reply_all."),
    ] = None,
) -> dict:
    args = parse_input(
        ReplyInput,
        {"message": message, "body_html": body_html, "reply_all": reply_all, "to": to, "cc": cc},
    )
    entry = mailbox_entry(ctx.deps, args.message)
    recipients = _approved_recipients(ctx, args)
    state = MailWriteState(action="reply", message_id=outgoing_message_id(ctx, entry.external_id))
    reference = args.message

    async def operation(entry):
        async def prepare() -> PreparedIntegrationWrite:
            client = await client_for_entry(ctx.deps, entry)
            original = await read_original(
                client,
                folder=reference.folder,
                uidvalidity=reference.uidvalidity,
                uid=reference.uid,
            )
            in_reply_to, references = reply_threading(original)
            mail = OutgoingMail(
                to=recipients.to or [],
                cc=recipients.cc or [],
                subject=reply_subject(original.subject),
                body_html=args.body_html,
                in_reply_to=in_reply_to,
                references=references,
            )
            pending = pending_write_detail(
                entry,
                state,
                fields={
                    "recipient_count": len(mail.to),
                    "cc_count": len(mail.cc),
                    "reply_all": args.reply_all,
                },
            )

            async def mutate() -> None:
                await send_and_file(
                    ctx,
                    client,
                    mail,
                    sender=entry.external_id,
                    state=state,
                    operation="reply_to_message",
                )

            return PreparedIntegrationWrite(pending, mutate)

        callbacks = MailWriteCallbacks(state, prepare)
        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="icloud_mail_reply_to_message",
            operation="reply_to_message",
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


def _approved_recipients(ctx: RunContext[RuntimeDeps], args: ReplyInput) -> ReplyInput:
    """Returns the recipients the approver saw, unless they changed them on the card.

    Approval already requires a recipient check after the message or Reply All changes.
    """
    shown = approved_display_args(ctx)
    message = shown.get("message")
    shown_key = (
        tuple(message.get(key) for key in ("mailbox_id", "folder", "uidvalidity", "uid"))
        if isinstance(message, dict)
        else None
    )
    target = args.message
    same_reply = shown.get("reply_all") == args.reply_all and shown_key == (
        target.mailbox_id,
        target.folder,
        target.uidvalidity,
        target.uid,
    )
    to = args.to if args.to is not None else shown.get("to")
    if not to or not same_reply:
        raise ModelRetry(
            "The message or Reply All changed after the recipients were shown. Prepare the "
            "reply again so the card shows who it goes to."
        )
    return parse_input(
        ReplyInput,
        {
            **args.model_dump(exclude={"message"}),
            "message": args.message,
            "to": to,
            "cc": args.cc if args.cc is not None else shown.get("cc"),
        },
    )


async def reply_display_args(deps: RuntimeDeps, args: dict) -> dict:
    """Shows who the reply goes to and its subject, read from the original headers."""
    parsed = parse_input(ReplyInput, args)
    entry = mailbox_entry(deps, parsed.message)
    client = await client_for_entry(deps, entry)
    reference = parsed.message
    original = await read_original(
        client, folder=reference.folder, uidvalidity=reference.uidvalidity, uid=reference.uid
    )
    to, cc = reply_recipients(original, entry.external_id, reply_all=parsed.reply_all)
    values = parsed.model_dump(mode="json")
    values["to"] = parsed.to or to
    values["cc"] = parsed.cc if parsed.cc is not None else cc
    values["subject"] = reply_subject(original.subject)
    return await flag_suppressed_recipients(
        deps.db, workspace_id=deps.workspace.id, display_args=values
    )


DEFINITION = RuntimeToolDefinition(
    name="icloud_mail_reply_to_message",
    function=icloud_mail_reply_to_message,
    description=(
        "Replies to an iCloud Mail message from search, in the same conversation. The reply goes "
        "to the sender, or with reply_all to everyone on the message. The original isn't quoted."
    ),
    provider="icloud_mail",
    label="Reply in iCloud Mail",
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
    approval_display_args=reply_display_args,
    approval_review_fields=("message", "reply_all"),
    approval_input_model=ReplyInput,
    presentation=ToolPresentation(
        icon="icloud_mail",
        running_label="Sending iCloud Mail reply",
        completed_label="Sent iCloud Mail reply",
        failed_label="Couldn't Send iCloud Mail Reply",
        approval_title="Reply in iCloud Mail",
        approval_prompt="Your reply is sent in the same conversation, without the quoted message.",
        approve_label="Approve & Send",
        arg_fields=(
            ToolFieldPresentation(
                key="message",
                label="Message",
                format="entity",
                editable=True,
                entity_kind="icloud_mail_message",
            ),
            ToolFieldPresentation(
                key="to", label="To", format="list", editable=True, secondary=True
            ),
            ToolFieldPresentation(key="body_html", label="Reply", format="html", editable=True),
            ToolFieldPresentation(
                key="cc", label="Cc", format="list", editable=True, secondary=True
            ),
            ToolFieldPresentation(
                key="reply_all", label="Reply All", format="boolean", editable=True, secondary=True
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
