# apps/api/integrations/icloud_calendar/tools/cancel_event.py

"""Cancel an iCloud event or one occurrence through the shared approval and audit runtime."""

import asyncio
from datetime import UTC, datetime
from functools import partial
from typing import Annotated
from urllib.parse import urljoin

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
from services.integrations.context.targeted import run_context_scope
from services.integrations.operations import run_audited_integration_operation
from services.integrations.write_inputs import model_input
from services.integrations.write_lifecycle import PreparedIntegrationWrite

from ..operations.writes import (
    Account,
    CalendarWriteState,
    StoredEvent,
    cancelled_event,
    delete_event,
    invitees,
    not_organizer,
    organised_elsewhere,
    read_stored_event,
    save_event,
    write_target,
)
from ..references import ICloudEventReference
from .mutations import CancelEventInput
from .schemas import WriteOutput
from .utils import RESULTS_FIELD, bounded_output, calendar_client, collection_url, list_zone
from .writes import (
    ICLOUD_CALENDAR_WRITE_BINDING,
    CalendarWriteCallbacks,
    account,
    event_write_entry,
    pending_write_detail,
    write_display_args,
)


def _validate_args(ctx: RunContext[RuntimeDeps], **args) -> None:
    event_write_entry(ctx.deps, model_input(lambda: CancelEventInput.model_validate(args)).event)


def _plan(stored: StoredEvent, reference: ICloudEventReference, owner: Account, zone, state):
    """Decides the cancellation from the stored event: the iCalendar to save, or None to delete."""
    target = write_target(
        stored.calendar, reference.uid, reference.recurrence_id, zone, operation="cancel_event"
    ).component
    if organised_elsewhere(target, owner):
        raise not_organizer("cancel_event")
    others = invitees(target, owner)
    state.action = "cancelled" if others else "deleted"
    ics = cancelled_event(
        stored,
        uid=reference.uid,
        recurrence_id=reference.recurrence_id,
        zone=zone,
        now=datetime.now(UTC),
    )
    return ics, len(others)


async def icloud_calendar_cancel_event(
    ctx: RunContext[RuntimeDeps],
    event: Annotated[
        ICloudEventReference, Field(description="Event to cancel, from list or read events.")
    ],
) -> dict:
    args = model_input(lambda: CancelEventInput(event=event))
    entry = event_write_entry(ctx.deps, args.event)
    reference = args.event

    async def operation(entry):
        state = CalendarWriteState(
            action="cancelled",
            href=reference.href,
            uid=reference.uid,
            recurrence_id=reference.recurrence_id,
        )
        url = urljoin(collection_url(entry), reference.href)

        async def prepare() -> PreparedIntegrationWrite:
            client = await calendar_client(ctx, entry)
            stored = await read_stored_event(
                client,
                collection_url=collection_url(entry),
                href=reference.href,
                operation="cancel_event",
            )
            # Parsing and repeat rules are CPU work on invitation text, so they stay off the loop.
            ics, attendee_count = await asyncio.to_thread(
                _plan, stored, reference, account(entry), list_zone(entry, None), state
            )
            pending = pending_write_detail(
                entry,
                action="cancel",
                fields={
                    "action": state.action,
                    "attendee_count": attendee_count,
                    "occurrence": reference.recurrence_id is not None,
                },
                href=reference.href,
            )

            async def mutate() -> None:
                if ics is None:
                    await delete_event(client, state=state, url=url, etag=stored.etag)
                else:
                    await save_event(
                        client,
                        state=state,
                        url=url,
                        ics=ics,
                        etag=stored.etag,
                        operation="cancel_event",
                    )

            return PreparedIntegrationWrite(pending, mutate)

        callbacks = CalendarWriteCallbacks(entry, state, prepare)
        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="icloud_calendar_cancel_event",
            operation="cancel_event",
            execute=callbacks.execute,
            prepare_pending_operation=callbacks.prepare,
        )

    return bounded_output(
        await run_context_scope(
            ctx,
            binding=ICLOUD_CALENDAR_WRITE_BINDING,
            provider_scope_id=entry.external_id,
            operation=operation,
        )
    )


DEFINITION = RuntimeToolDefinition(
    name="icloud_calendar_cancel_event",
    function=icloud_calendar_cancel_event,
    description=(
        "Cancels an iCloud event you organise, and iCloud emails attendees the cancellation. "
        "On a repeating event this cancels only the occurrence the reference names. You can't "
        "cancel someone else's meeting."
    ),
    provider="icloud_calendar",
    label="Cancel iCloud Event",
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
    integration_binding=ICLOUD_CALENDAR_WRITE_BINDING,
    approval_display_args=partial(write_display_args, CancelEventInput),
    approval_input_model=CancelEventInput,
    presentation=ToolPresentation(
        icon="icloud_calendar",
        running_label="Cancelling iCloud Event",
        completed_label="Cancelled iCloud Event",
        failed_label="Couldn't Cancel iCloud Event",
        approval_title="Cancel iCloud Event",
        approve_label="Approve & Cancel",
        approval_prompt=(
            "iCloud emails attendees the cancellation when you approve. An event with no "
            "attendees is deleted."
        ),
        arg_fields=(
            ToolFieldPresentation(
                key="event",
                label="Event",
                format="entity",
                editable=True,
                entity_kind="icloud_event",
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
