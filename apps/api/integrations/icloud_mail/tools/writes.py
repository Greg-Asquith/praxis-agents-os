# apps/api/integrations/icloud_mail/tools/writes.py

"""iCloud Mail send and draft targets, audit evidence, and outcomes."""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ValidationError
from pydantic_ai import ModelRetry

from core.exceptions.integration import IntegrationError, IntegrationFailureDisposition
from services.agents.runtime.tools.contract import IntegrationToolBinding
from services.audit_events import (
    AuditStatus,
    IntegrationOperationCounts,
    IntegrationOperationEffect,
    IntegrationOperationIntent,
    IntegrationOperationIntentGroup,
    IntegrationOperationOutcome,
    IntegrationOperationOutcomeGroup,
    IntegrationOperationTarget,
    PendingIntegrationOperationDetail,
    TerminalIntegrationOperationDetail,
    terminal_applied_operation_detail,
)
from services.email_suppressions import refuse_suppressed_recipients
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.operations import IntegrationAuditOutcome
from services.integrations.utils import integration_failure_code
from services.integrations.write_lifecycle import IntegrationWriteCallbacks

from ..client import PROVIDER_KEY, ICloudMailClient
from ..operations.send_message import OutgoingMail, build_message
from ..references import ICloudMailMessageReference
from .utils import ICLOUD_MAIL_BINDING

ICLOUD_MAIL_WRITE_BINDING = IntegrationToolBinding(
    provider_keys=ICLOUD_MAIL_BINDING.provider_keys,
    resource_types=ICLOUD_MAIL_BINDING.resource_types,
    requires_write=True,
)
_UNVERIFIED_SEND = (
    "iCloud Mail didn't confirm the send, so it may have gone. Check Sent Messages in iCloud "
    "Mail before trying again."
)
_UNVERIFIED_DRAFT = (
    "iCloud Mail didn't confirm the draft, so it may have been saved. Check Drafts in iCloud "
    "Mail before trying again."
)
_DRAFT_ACTIONS = frozenset({"draft", "edit_draft"})
_NO_SENT_COPY = "The email was sent, but a copy couldn't be saved in Sent Messages."


@dataclass
class MailWriteState:
    action: str
    message_id: str
    draft: ICloudMailMessageReference | None = None
    # A note on an applied write, such as a Sent copy that couldn't be saved.
    detail: str | None = None


def parse_input[T: BaseModel](model: type[T], args: dict) -> T:
    """Returns the parsed input, turning the first validation message into a model retry."""
    try:
        return model.model_validate(args)
    except ValidationError as exc:
        message = str(exc.errors()[0]["msg"]).removeprefix("Value error, ")
        raise ModelRetry(f"Review the iCloud Mail fields: {message}") from None


def mailbox_entry(
    deps, reference: ICloudMailMessageReference | None = None
) -> ResolvedContextEntry:
    """Returns the one selected mailbox that sends and saves, before any request to Apple."""
    active = deps.active_context
    entries = active.compatible_entries(ICLOUD_MAIL_BINDING) if active else ()
    if reference is not None:
        entries = tuple(entry for entry in entries if entry.external_id == reference.mailbox_id)
        if not entries:
            raise ModelRetry("The message must belong to a selected iCloud Mail mailbox.")
    if len(entries) != 1:
        raise ModelRetry("Select exactly one iCloud Mail mailbox first.")
    if not entries[0].write_allowed:
        raise ModelRetry(
            "This iCloud Mail connection can't send or save drafts yet. Refresh it in "
            "Integrations, then try again."
        )
    return entries[0]


def outgoing_message_id(ctx, account: str) -> str:
    """Returns the same Message-ID each time one approved call runs, for audit and threading."""
    token = uuid5(NAMESPACE_URL, f"praxis:icloud_mail:{ctx.deps.run.id}:{ctx.tool_call_id}")
    return f"<{token}@{account.rsplit('@', 1)[-1]}>"


async def refuse_listed_recipients(ctx, recipients: list[str], *, operation: str) -> None:
    await refuse_suppressed_recipients(
        ctx.deps.db,
        workspace_id=ctx.deps.workspace.id,
        addresses=recipients,
        provider_key=PROVIDER_KEY,
        operation=operation,
    )


async def send_and_file(
    ctx,
    client: ICloudMailClient,
    mail: OutgoingMail,
    *,
    sender: str,
    state: MailWriteState,
    operation: str,
) -> None:
    """Sends the email, then files a copy with its Bcc in Sent Messages."""
    await refuse_listed_recipients(ctx, mail.recipients, operation=operation)
    now = datetime.now(UTC)
    message = build_message(mail, sender=sender, message_id=state.message_id, now=now)
    await client.send(operation, message, mail.recipients)
    copy = build_message(mail, sender=sender, message_id=state.message_id, now=now, keep_bcc=True)
    try:
        await client.file_sent(operation, copy, state.message_id, now)
    except IntegrationError:
        # The email has gone, so a missing copy is a note, not a failed send.
        state.detail = _NO_SENT_COPY


def draft_reference(
    entry: ResolvedContextEntry, saved: tuple[str, int, int] | None
) -> ICloudMailMessageReference | None:
    """Returns a reference to the saved draft, with a fixed label like search results."""
    if saved is None:
        return None
    folder, uidvalidity, uid = saved
    return ICloudMailMessageReference(
        mailbox_id=entry.external_id,
        folder=folder,
        uidvalidity=uidvalidity,
        uid=uid,
        label="iCloud Mail draft",
        scope_label=entry.display_name[:500],
    )


def pending_write_detail(
    entry: ResolvedContextEntry, state: MailWriteState, *, fields: dict
) -> PendingIntegrationOperationDetail:
    # Counts only: subjects and addresses stay out of the audit trail.
    return PendingIntegrationOperationDetail(
        target=IntegrationOperationTarget(
            entity_type="icloud_mailbox",
            external_id=entry.external_id,
            display_name=entry.display_name,
            integration_resource_id=str(entry.integration_resource_id),
        ),
        intent_groups=[
            IntegrationOperationIntentGroup(
                key=f"message:{state.action}",
                action=state.action,
                entity_type="icloud_mail_message",
                external_id=state.message_id,
                items=[IntegrationOperationIntent(fields=fields)],
            )
        ],
    )


class MailWriteCallbacks(IntegrationWriteCallbacks):
    def __init__(self, state: MailWriteState, prepare_operation):
        super().__init__(
            prepare_operation=prepare_operation,
            successful=lambda pending: _successful_outcome(pending, state),
            failed=lambda pending, exc: _failed_outcome(pending, state, exc),
            cancelled=lambda exc, pending: _attach_cancellation(exc, pending, state),
        )


def _result(
    state: MailWriteState, *, outcome: str, error_code: str | None = None, detail: str | None = None
) -> dict:
    return {
        "message_id": state.message_id,
        "action": state.action,
        "outcome": outcome,
        "error_code": error_code,
        "detail": detail,
        "draft": state.draft.model_dump(mode="json") if state.draft else None,
    }


def _successful_outcome(pending, state: MailWriteState):
    return IntegrationAuditOutcome(
        _result(state, outcome="applied", detail=state.detail),
        external_ref=state.message_id,
        operation_detail=terminal_applied_operation_detail(pending, external_ref=state.message_id),
    )


def _failed_detail(pending, state: MailWriteState, *, ambiguous: bool, error_code: str):
    status = "unverified" if ambiguous else "failed"
    counts = {
        "applied": 0,
        "skipped": 0,
        "failed": int(not ambiguous),
        "unverified": int(ambiguous),
    }
    return TerminalIntegrationOperationDetail(
        target=pending.target,
        intent_groups=pending.intent_groups,
        outcome_groups=[
            IntegrationOperationOutcomeGroup(
                key=pending.intent_groups[0].key,
                outcomes=[
                    IntegrationOperationOutcome(
                        intent_index=0,
                        status=status,
                        effects=[
                            IntegrationOperationEffect(
                                status=status,
                                error_code=error_code,
                                fields={"action": state.action},
                            )
                        ],
                    )
                ],
            )
        ],
        intent_counts=IntegrationOperationCounts(**counts),
        effect_counts=IntegrationOperationCounts(**counts),
    )


def _failed_outcome(pending, state: MailWriteState, exc):
    ambiguous = getattr(exc, "failure_disposition", None) in {
        None,
        IntegrationFailureDisposition.AMBIGUOUS,
    }
    error_code = "unverified_mutation" if ambiguous else integration_failure_code(exc)
    unverified = _UNVERIFIED_DRAFT if state.action in _DRAFT_ACTIONS else _UNVERIFIED_SEND
    detail = unverified if ambiguous else getattr(exc, "user_message", None)
    result = _result(
        state, outcome="unverified" if ambiguous else "failed", error_code=error_code, detail=detail
    )
    return IntegrationAuditOutcome(
        result,
        status=AuditStatus.UNVERIFIED if ambiguous else AuditStatus.FAILURE,
        external_ref=state.message_id,
        operation_detail=_failed_detail(pending, state, ambiguous=ambiguous, error_code=error_code),
        unverified_result=result if ambiguous else None,
    )


def _attach_cancellation(exc, pending, state: MailWriteState):
    disposition = getattr(exc, "failure_disposition", IntegrationFailureDisposition.AMBIGUOUS)
    exc.failure_disposition = disposition
    exc.operation_detail = _failed_detail(
        pending,
        state,
        ambiguous=disposition is IntegrationFailureDisposition.AMBIGUOUS,
        error_code="cancelled",
    )
