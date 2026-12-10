# apps/api/integrations/icloud_calendar/tools/writes.py

"""iCloud Calendar write targets, approved values, and audit evidence."""

from collections.abc import Callable
from datetime import date, datetime
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from pydantic_ai import ModelRetry

from core.exceptions.integration import IntegrationFailureDisposition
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
from services.integrations.approved_display_args import approved_display_args
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.local_time import parse_local_datetime
from services.integrations.operations import IntegrationAuditOutcome
from services.integrations.utils import integration_failure_code
from services.integrations.write_lifecycle import IntegrationWriteCallbacks

from ..operations.writes import Account, CalendarWriteState, identity
from ..references import ICloudCalendarReference, ICloudEventReference
from .utils import ICLOUD_CALENDAR_BINDING, event_entry, list_zone, requested_zone

ICLOUD_CALENDAR_WRITE_BINDING = IntegrationToolBinding(
    provider_keys=ICLOUD_CALENDAR_BINDING.provider_keys,
    resource_types=ICLOUD_CALENDAR_BINDING.resource_types,
    requires_write=True,
)
_FAILURE_DETAIL = {
    "event_changed": "The event changed in iCloud after Praxis read it. Read it again first.",
    "calendar_read_only": "iCloud refused the change. You may only be able to view this calendar.",
}


def model_input[T](parse: Callable[[], T]) -> T:
    """Returns the parsed input, turning a validation message into a model retry."""
    try:
        return parse()
    except ValueError as exc:
        raise ModelRetry(str(exc)) from None


def writable_entries(holder) -> tuple[ResolvedContextEntry, ...]:
    """Returns the selected calendars that agents can write to, from deps or a resolver."""
    active = holder.active_context
    entries = active.compatible_entries(ICLOUD_CALENDAR_BINDING) if active else ()
    return tuple(entry for entry in entries if entry.write_allowed)


def calendar_reference(entry: ResolvedContextEntry) -> ICloudCalendarReference:
    # The calendar name is the person's own label for a resource they selected.
    return ICloudCalendarReference(
        calendar_id=entry.external_id, label=entry.display_name[:500] or "iCloud calendar"
    )


def select_calendar_entry(deps, calendar: ICloudCalendarReference | None) -> ResolvedContextEntry:
    """Returns the one writable calendar a new event goes in."""
    entries = writable_entries(deps)
    if calendar is not None:
        entry = next((item for item in entries if item.external_id == calendar.calendar_id), None)
        if entry is None:
            raise ModelRetry("The calendar must be a selected iCloud calendar you can edit.")
        return entry
    if len(entries) == 1:
        return entries[0]
    if not entries:
        raise ModelRetry("Select an iCloud calendar you can edit before creating an event.")
    names = ", ".join(entry.display_name for entry in entries)
    raise ModelRetry(f"Choose the calendar for this event. Selected calendars: {names}.")


def event_write_entry(deps, event: ICloudEventReference) -> ResolvedContextEntry:
    """Returns the selected, writable calendar holding the event, before any request."""
    entry = event_entry(deps, event)
    if not entry.write_allowed:
        raise ModelRetry("You can only view this iCloud calendar, so its events can't change.")
    return entry


def account(entry: ResolvedContextEntry) -> Account:
    """Returns the account's addresses and identities that discovery recorded."""
    metadata = entry.permissions_metadata
    addresses = tuple(_strings(metadata.get("user_addresses")))
    identities = [*_strings(metadata.get("user_identities")), *(f"mailto:{a}" for a in addresses)]
    return Account(addresses, frozenset(identity(value) for value in identities))


def refuse_self_invite(entry: ResolvedContextEntry, attendees: list[str] | None) -> None:
    """Asks again when an attendee is the account itself, which iCloud wouldn't invite."""
    owner = account(entry)
    own = [address for address in attendees or [] if owner.is_self(f"mailto:{address}")]
    if own:
        raise ModelRetry(
            f"{own[0]} is this iCloud account's own address, and the account organises the "
            "event, so it isn't invited. Leave it out of attendees."
        )


def _strings(value: object) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def event_uid(ctx) -> str:
    """Returns the same UID each time one approved call runs, so a rerun can't duplicate it."""
    return str(uuid5(NAMESPACE_URL, f"praxis:icloud_calendar:{ctx.deps.run.id}:{ctx.tool_call_id}"))


def event_time(value: str, zone: ZoneInfo, *, all_day: bool, field: str) -> date | datetime:
    local = parse_local_datetime(value, field=field)
    return local.date() if all_day else local.replace(tzinfo=zone)


def approved_default(ctx, key: str, value):
    """Returns the value, else the default the approver saw for it."""
    return value if value is not None else approved_display_args(ctx).get(key)


def write_display_args(input_model, deps, args: dict) -> dict:
    """Shows the calendar and time zone a write uses when the agent left them out."""
    try:
        parsed = input_model.model_validate(args)
    except ValidationError:
        raise ValueError("Review the iCloud event fields and their required values.") from None
    values = parsed.model_dump(mode="json")
    if "calendar" in values:
        entry = select_calendar_entry(deps, parsed.calendar)
        values["calendar"] = calendar_reference(entry).model_dump(mode="json")
        values["attendees"] = values["attendees"] or []
        # The card hides the calendar picker when there is nothing else to pick.
        values["_calendar_choice"] = len(writable_entries(deps)) > 1
    else:
        entry = event_write_entry(deps, parsed.event)
    if "time_zone" in values:
        values["time_zone"] = list_zone(entry, requested_zone(parsed.time_zone)).key
    return values


def pending_write_detail(
    entry: ResolvedContextEntry, *, action: str, fields: dict, href: str | None = None
) -> PendingIntegrationOperationDetail:
    return PendingIntegrationOperationDetail(
        target=IntegrationOperationTarget(
            entity_type="icloud_calendar",
            external_id=entry.external_id,
            display_name=entry.display_name,
            integration_resource_id=str(entry.integration_resource_id),
        ),
        intent_groups=[
            IntegrationOperationIntentGroup(
                key=f"event:{action}",
                action=action,
                entity_type="icloud_event",
                external_id=href,
                items=[IntegrationOperationIntent(fields=fields)],
            )
        ],
    )


class CalendarWriteCallbacks(IntegrationWriteCallbacks):
    def __init__(self, entry, state: CalendarWriteState, prepare_operation):
        super().__init__(
            prepare_operation=prepare_operation,
            successful=lambda pending: _successful_outcome(entry, pending, state),
            failed=lambda pending, exc: _failed_outcome(entry, pending, state, exc),
            cancelled=lambda exc, pending: _attach_cancellation(exc, pending, state),
        )


def write_result(
    entry: ResolvedContextEntry,
    state: CalendarWriteState,
    *,
    outcome: str,
    error_code: str | None = None,
    detail: str | None = None,
) -> dict:
    event = None
    # A create that failed made nothing, so there is no event to name.
    if state.href and state.uid and not (state.action == "create" and outcome == "failed"):
        event = ICloudEventReference(
            calendar_id=entry.external_id,
            href=state.href,
            uid=state.uid,
            recurrence_id=state.recurrence_id,
            label="iCloud event",
            scope_label=entry.display_name[:500],
        )
    return {
        "event": event,
        "action": state.action,
        "outcome": outcome,
        "error_code": error_code,
        "detail": detail,
    }


def _successful_outcome(entry, pending, state: CalendarWriteState):
    return IntegrationAuditOutcome(
        write_result(entry, state, outcome="applied"),
        external_ref=state.href,
        operation_detail=terminal_applied_operation_detail(pending, external_ref=state.href),
    )


def _failed_detail(pending, state: CalendarWriteState, *, ambiguous: bool, error_code: str):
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


def _failed_outcome(entry, pending, state: CalendarWriteState, exc):
    ambiguous = getattr(exc, "failure_disposition", None) in {
        None,
        IntegrationFailureDisposition.AMBIGUOUS,
    }
    error_code = "unverified_mutation" if ambiguous else integration_failure_code(exc)
    detail = (
        "iCloud didn't confirm the change. Check the calendar before trying again."
        if ambiguous
        else _FAILURE_DETAIL.get(error_code)
    )
    result = write_result(
        entry,
        state,
        outcome="unverified" if ambiguous else "failed",
        error_code=error_code,
        detail=detail,
    )
    return IntegrationAuditOutcome(
        result,
        status=AuditStatus.UNVERIFIED if ambiguous else AuditStatus.FAILURE,
        external_ref=state.href,
        operation_detail=_failed_detail(pending, state, ambiguous=ambiguous, error_code=error_code),
        unverified_result=result if ambiguous else None,
    )


def _attach_cancellation(exc, pending, state: CalendarWriteState):
    disposition = getattr(exc, "failure_disposition", IntegrationFailureDisposition.AMBIGUOUS)
    exc.failure_disposition = disposition
    exc.operation_detail = _failed_detail(
        pending,
        state,
        ambiguous=disposition is IntegrationFailureDisposition.AMBIGUOUS,
        error_code="cancelled",
    )
