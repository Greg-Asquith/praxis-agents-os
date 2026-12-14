# apps/api/integrations/google_drive/tools/writes.py

"""Google Drive write targets, Google's confirmations, and audit evidence for creates and copies."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic_ai import ModelRetry, RunContext

from core.exceptions.integration import IntegrationError
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import IntegrationToolBinding
from services.audit_events import (
    AuditStatus,
    IntegrationOperationIntent,
    IntegrationOperationIntentGroup,
    IntegrationOperationTarget,
    PendingIntegrationOperationDetail,
    terminal_applied_operation_detail,
    terminal_failed_operation_detail,
    terminal_skipped_operation_detail,
)
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.context.targeted import run_context_scope
from services.integrations.mcp import (
    McpClient,
    VendorConfirmationAnswer,
    VendorConfirmationRequiredError,
    vendor_confirmation_audit_fields,
    with_vendor_confirmation,
)
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)
from services.integrations.utils import integration_failure_code
from services.integrations.write_lifecycle import (
    IntegrationWriteCallbacks,
    PreparedIntegrationWrite,
    attach_cancelled_write,
    failure_is_ambiguous,
)

from ..operations.find_new_files import find_new_files
from ..operations.utils import GOOGLE_FOLDER_TYPE
from ..references import GoogleDriveFileReference
from .utils import DRIVE_BINDING, bounded_output, drive_client

type DriveWriteAction = Literal["create", "copy"]

DRIVE_WRITE_BINDING = IntegrationToolBinding(
    provider_keys=DRIVE_BINDING.provider_keys,
    resource_types=DRIVE_BINDING.resource_types,
    requires_write=True,
)
_UNVERIFIED_DETAIL = (
    "Google Drive didn't confirm the file. Check the possible matches in Drive before trying again."
)


@dataclass
class DriveWriteState:
    action: DriveWriteAction
    confirmed_with: str | None = None
    file: dict[str, Any] | None = None
    candidates: list[dict[str, Any]] = field(default_factory=list)
    confirmation: VendorConfirmationRequiredError | None = None


@dataclass(frozen=True)
class DriveWrite:
    """One create or copy: what it sends, what audit records, and how to find it if lost."""

    action: DriveWriteAction
    fields: dict[str, Any]
    send: Callable[[McpClient, VendorConfirmationAnswer | None], Awaitable[dict[str, Any]]]
    title: str | None
    parent_id: str | None


def write_entry(deps, *references: GoogleDriveFileReference | None) -> ResolvedContextEntry:
    """Returns the one selected account the write goes to, before any request."""
    active = deps.active_context
    entries = active.compatible_entries(DRIVE_WRITE_BINDING) if active else ()
    accounts = {reference.account_id for reference in references if reference is not None}
    if len(accounts) > 1:
        raise ModelRetry("The file and the folder must be in the same Google Drive account.")
    matching = [entry for entry in entries if not accounts or entry.external_id in accounts]
    if len(matching) != 1:
        if accounts:
            raise ModelRetry(
                "That Google Drive account isn't selected. Ask the person to select it."
            )
        raise ModelRetry(
            "Select one Google Drive account, or choose a folder in the account to use."
            if matching
            else "Select a Google Drive account before creating files."
        )
    entry = matching[0]
    if not entry.write_allowed:
        raise ModelRetry(
            f"Agents can only read the Google Drive for {entry.display_name}. Ask the person to "
            "reconnect Google Drive and allow Praxis to create files."
        )
    return entry


def folder_id(folder: GoogleDriveFileReference | None) -> str | None:
    """Returns the folder's ID, refusing a reference that is known to be a file."""
    if folder is None:
        return None
    if folder.mime_type not in (None, GOOGLE_FOLDER_TYPE):
        raise ModelRetry("That reference is a file. Choose a folder to put the new file in.")
    return folder.file_id


async def run_drive_write(
    ctx: RunContext[RuntimeDeps], *, entry: ResolvedContextEntry, write: DriveWrite
) -> dict:
    """Runs one audited write, suspending the run when Google asks the person to confirm it."""

    async def attempt(answer: VendorConfirmationAnswer | None) -> dict:
        state = DriveWriteState(
            action=write.action,
            confirmed_with=vendor_confirmation_audit_fields(answer)["confirmation_choice_label"]
            if answer
            else None,
        )
        output = bounded_output(
            await run_context_scope(
                ctx,
                binding=DRIVE_WRITE_BINDING,
                provider_scope_id=entry.external_id,
                operation=lambda entry: _audited(ctx, entry, write, state, answer),
            )
        )
        # The context runner turns failures into results, so the form is raised here instead.
        if state.confirmation is not None:
            raise state.confirmation
        return output

    return await with_vendor_confirmation(ctx, attempt, answerer_user_id=ctx.deps.user.id)


async def _audited(ctx, entry, write: DriveWrite, state: DriveWriteState, answer):
    started = datetime.now(UTC)

    async def prepare() -> PreparedIntegrationWrite:
        client = drive_client(ctx, entry)
        fields = dict(write.fields)
        if answer is not None:
            fields.update(vendor_confirmation_audit_fields(answer))
        pending = _pending_detail(entry, action=write.action, fields=fields)

        async def mutate() -> None:
            try:
                state.file = await write.send(client, answer)
            except Exception as exc:
                if failure_is_ambiguous(exc):
                    state.candidates = await _candidates(client, entry, write, started)
                raise

        return PreparedIntegrationWrite(pending, mutate)

    callbacks = IntegrationWriteCallbacks(
        prepare_operation=prepare,
        successful=lambda pending: _successful(entry, pending, state),
        failed=lambda pending, exc: _failed(pending, state, exc),
        cancelled=lambda exc, pending: attach_cancelled_write(exc, pending, action=write.action),
    )
    return await run_audited_integration_operation(
        ctx,
        entry,
        tool_name=f"google_drive_{write.action}_file",
        operation=f"{write.action}_file",
        execute=callbacks.execute,
        prepare_pending_operation=callbacks.prepare,
    )


async def _candidates(client, entry, write: DriveWrite, started: datetime) -> list[dict]:
    # Without a title or folder the search would list the person's unrelated new files.
    if write.title is None and write.parent_id is None:
        return []
    # Best effort: the write is already recorded as unverified, so a failed search adds nothing.
    try:
        return await find_new_files(
            client,
            account_id=entry.external_id,
            since=started,
            title=write.title,
            parent_id=write.parent_id,
        )
    except Exception:
        return []


def _pending_detail(entry, *, action: str, fields: dict) -> PendingIntegrationOperationDetail:
    return PendingIntegrationOperationDetail(
        target=IntegrationOperationTarget(
            entity_type="google_drive_account",
            external_id=entry.external_id,
            display_name=entry.display_name,
            integration_resource_id=str(entry.integration_resource_id),
        ),
        intent_groups=[
            IntegrationOperationIntentGroup(
                key=f"file:{action}",
                action=action,
                entity_type="google_drive_file",
                items=[IntegrationOperationIntent(fields=fields)],
            )
        ],
    )


def _result(state: DriveWriteState, *, outcome: str, error_code=None, detail=None) -> dict:
    return {
        "action": state.action,
        "outcome": outcome,
        "file": state.file,
        "candidates": state.candidates,
        "error_code": error_code,
        "detail": detail[:1000] if detail else None,
        "confirmed_with": state.confirmed_with,
    }


def _successful(entry, pending, state: DriveWriteState):
    file_ref = f"{entry.external_id}:{state.file['reference'].file_id}"
    return IntegrationAuditOutcome(
        _result(state, outcome="applied"),
        external_ref=file_ref,
        operation_detail=terminal_applied_operation_detail(pending, external_ref=file_ref),
    )


def _failed(pending, state: DriveWriteState, exc: Exception):
    if isinstance(exc, VendorConfirmationRequiredError):
        # Google ran nothing, so the attempt closes as skipped; the answer starts a fresh one.
        state.confirmation = exc
        return IntegrationAuditOutcome(
            _result(state, outcome="failed", error_code=exc.error_code, detail=exc.user_message),
            operation_detail=terminal_skipped_operation_detail(
                pending, action=state.action, reason=exc.error_code
            ),
        )
    ambiguous = failure_is_ambiguous(exc)
    error_code = "unverified_mutation" if ambiguous else integration_failure_code(exc)
    if ambiguous:
        detail = _UNVERIFIED_DETAIL
    else:
        detail = exc.user_message if isinstance(exc, IntegrationError) else None
    result = _result(
        state,
        outcome="unverified" if ambiguous else "failed",
        error_code=error_code,
        detail=detail,
    )
    return IntegrationAuditOutcome(
        result,
        status=AuditStatus.UNVERIFIED if ambiguous else AuditStatus.FAILURE,
        operation_detail=terminal_failed_operation_detail(
            pending, action=state.action, ambiguous=ambiguous, error_code=error_code
        ),
        unverified_result=result if ambiguous else None,
    )
