# apps/api/integrations/icloud_mail/tools/create_draft.py

"""Save an iCloud Mail draft through the shared approval and audit runtime."""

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

from ..client import ICloudMailClient
from ..operations.save_draft import save_draft
from ..operations.send_message import (
    OutgoingMail,
    build_message,
    read_original,
    reply_recipients,
    reply_subject,
    reply_threading,
)
from ..references import ICloudMailMessageReference
from .mutations import CreateDraftInput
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
    mailbox_entry(ctx.deps, parse_input(CreateDraftInput, args).reply_to)


async def icloud_mail_create_draft(
    ctx: RunContext[RuntimeDeps],
    to: Annotated[AddressList | None, Field(description="Recipient email addresses.")] = None,
    subject: Annotated[str | None, Field(min_length=1, max_length=998)] = None,
    body_html: Annotated[
        str,
        Field(
            max_length=50_000,
            description="HTML email body. A plain-text alternative is derived automatically.",
        ),
    ] = "",
    cc: AddressList | None = None,
    bcc: AddressList | None = None,
    reply_to: Annotated[
        ICloudMailMessageReference | None,
        Field(
            description=(
                "Message from search to draft a reply to. Leave out to, cc, and subject to take "
                "them from that message."
            )
        ),
    ] = None,
    reply_all: Annotated[
        bool, Field(description="With reply_to, also address everyone else on the message.")
    ] = False,
) -> dict:
    args = parse_input(
        CreateDraftInput,
        {
            "to": to,
            "subject": subject,
            "body_html": body_html,
            "cc": cc,
            "bcc": bcc,
            "reply_to": reply_to,
            "reply_all": reply_all,
        },
    )
    entry = mailbox_entry(ctx.deps, args.reply_to)
    state = MailWriteState(action="draft", message_id=outgoing_message_id(ctx, entry.external_id))

    async def operation(entry):
        async def prepare() -> PreparedIntegrationWrite:
            client = await client_for_entry(ctx.deps, entry)
            mail = await _draft_mail(client, entry.external_id, args)
            pending = pending_write_detail(
                entry,
                state,
                fields={
                    "recipient_count": len(mail.to),
                    "cc_count": len(mail.cc),
                    "bcc_count": len(mail.bcc),
                    "reply": args.reply_to is not None,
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
                saved = await save_draft(client, "create_draft", message, saved_at=now)
                state.draft = draft_reference(entry, saved)

            return PreparedIntegrationWrite(pending, mutate)

        callbacks = MailWriteCallbacks(state, prepare)
        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="icloud_mail_create_draft",
            operation="create_draft",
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


async def _draft_mail(
    client: ICloudMailClient, account: str, args: CreateDraftInput
) -> OutgoingMail:
    """Returns the draft to save; a reply draft fills what it's missing from the original."""
    given = OutgoingMail(
        to=args.to or [],
        subject=args.subject or "",
        body_html=args.body_html,
        cc=args.cc or [],
        bcc=args.bcc or [],
    )
    reference = args.reply_to
    if reference is None:
        return given
    original = await read_original(
        client, folder=reference.folder, uidvalidity=reference.uidvalidity, uid=reference.uid
    )
    to, cc = reply_recipients(original, account, reply_all=args.reply_all)
    in_reply_to, references = reply_threading(original)
    return OutgoingMail(
        to=given.to if args.to is not None else to,
        subject=given.subject or reply_subject(original.subject),
        body_html=given.body_html,
        cc=given.cc if args.cc is not None else cc,
        bcc=given.bcc,
        in_reply_to=in_reply_to,
        references=references,
    )


async def _display_args(deps: RuntimeDeps, args: dict) -> dict:
    """Shows the draft as it will be saved, with a reply's recipients and subject filled in."""
    parsed = parse_input(CreateDraftInput, args)
    entry = mailbox_entry(deps, parsed.reply_to)
    values = parsed.model_dump(mode="json")
    if parsed.reply_to is None:
        return values | {key: values[key] or [] for key in ("to", "cc", "bcc")}
    mail = await _draft_mail(await client_for_entry(deps, entry), entry.external_id, parsed)
    return values | {"to": mail.to, "cc": mail.cc, "bcc": mail.bcc, "subject": mail.subject}


DEFINITION = RuntimeToolDefinition(
    name="icloud_mail_create_draft",
    function=icloud_mail_create_draft,
    description=(
        "Saves an email in the selected iCloud Mail mailbox's Drafts folder without sending it, "
        "for the person to review and send from iCloud Mail. With reply_to, the draft answers "
        "that message in its conversation; the original isn't quoted. To change a saved draft, "
        "use icloud_mail_edit_draft."
    ),
    provider="icloud_mail",
    label="Save iCloud Mail Draft",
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
    approval_input_model=CreateDraftInput,
    presentation=ToolPresentation(
        icon="icloud_mail",
        running_label="Saving iCloud Mail draft",
        completed_label="Saved iCloud Mail draft",
        failed_label="Couldn't Save iCloud Mail Draft",
        approval_title="Save iCloud Mail Draft",
        approval_prompt="The agent wants to save this draft in your iCloud Mail. Nothing is sent.",
        approve_label="Approve & Save",
        arg_fields=(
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
            ToolFieldPresentation(
                key="reply_to",
                label="Reply To",
                format="entity",
                editable=True,
                secondary=True,
                entity_kind="icloud_mail_message",
            ),
            ToolFieldPresentation(
                key="reply_all", label="Reply All", format="boolean", editable=True, secondary=True
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
