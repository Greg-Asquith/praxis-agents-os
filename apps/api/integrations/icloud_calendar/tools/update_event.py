# apps/api/integrations/icloud_calendar/tools/update_event.py

"""Update an iCloud event or one occurrence through the shared approval and audit runtime."""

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
from services.integrations.write_lifecycle import PreparedIntegrationWrite

from ..operations.writes import (
    CalendarWriteState,
    EventFields,
    changed_event,
    read_stored_event,
    save_event,
)
from ..references import ICloudEventReference
from .mutations import UpdateEventInput
from .schemas import WriteOutput
from .utils import (
    RESULTS_FIELD,
    TimeZone,
    bounded_output,
    calendar_client,
    collection_url,
    list_zone,
    requested_zone,
)
from .writes import (
    ICLOUD_CALENDAR_WRITE_BINDING,
    CalendarWriteCallbacks,
    account,
    approved_default,
    event_time,
    event_write_entry,
    model_input,
    pending_write_detail,
    refuse_self_invite,
    write_display_args,
)

_CHANGE_KEYS = ("subject", "start", "attendees", "description", "location")
type LocalDateTime = Annotated[
    str | None,
    Field(
        min_length=10,
        max_length=32,
        description="Local date and time without a UTC offset, such as 2026-11-16T09:00:00.",
    ),
]


def _validate_args(ctx: RunContext[RuntimeDeps], **args) -> None:
    parsed = model_input(lambda: UpdateEventInput.model_validate(args))
    refuse_self_invite(event_write_entry(ctx.deps, parsed.event), parsed.attendees)


async def icloud_calendar_update_event(
    ctx: RunContext[RuntimeDeps],
    event: Annotated[
        ICloudEventReference, Field(description="Event to change, from list or read events.")
    ],
    subject: Annotated[str | None, Field(max_length=255)] = None,
    start: LocalDateTime = None,
    end: LocalDateTime = None,
    time_zone: TimeZone = None,
    attendees: Annotated[
        list[str] | None,
        Field(max_length=100, description="Replaces the whole attendee list."),
    ] = None,
    description: Annotated[str | None, Field(max_length=20_000)] = None,
    location: Annotated[str | None, Field(max_length=255)] = None,
) -> dict:
    args = model_input(
        lambda: UpdateEventInput(
            event=event,
            subject=subject,
            start=start,
            end=end,
            time_zone=time_zone,
            attendees=attendees,
            description=description,
            location=location,
        )
    )
    entry = event_write_entry(ctx.deps, args.event)
    moving = args.start is not None and args.end is not None
    shown = approved_default(ctx, "time_zone", args.time_zone) if moving else None
    zone = list_zone(entry, requested_zone(shown))
    reference = args.event

    async def operation(entry):
        state = CalendarWriteState(
            action="update",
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
                operation="update_event",
            )
            fields = EventFields(
                subject=args.subject,
                start=event_time(args.start, zone, all_day=False, field="start")
                if args.start
                else None,
                end=event_time(args.end, zone, all_day=False, field="end") if args.end else None,
                attendees=args.attendees,
                description=args.description,
                location=args.location,
            )
            # Parsing and repeat rules are CPU work on invitation text, so they stay off the loop.
            ics = await asyncio.to_thread(
                partial(
                    changed_event,
                    stored,
                    uid=reference.uid,
                    recurrence_id=reference.recurrence_id,
                    fields=fields,
                    account=account(entry),
                    zone=zone,
                    now=datetime.now(UTC),
                )
            )
            detail = {
                "changed": [key for key in _CHANGE_KEYS if getattr(args, key) is not None],
                "occurrence": reference.recurrence_id is not None,
            }
            if args.attendees is not None:
                detail["attendee_count"] = len(args.attendees)
            if moving:
                detail |= {"start": args.start, "end": args.end, "time_zone": zone.key}
            pending = pending_write_detail(
                entry, action="update", fields=detail, href=reference.href
            )

            async def mutate() -> None:
                await save_event(
                    client,
                    state=state,
                    url=url,
                    ics=ics,
                    etag=stored.etag,
                    operation="update_event",
                )

            return PreparedIntegrationWrite(pending, mutate)

        callbacks = CalendarWriteCallbacks(entry, state, prepare)
        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="icloud_calendar_update_event",
            operation="update_event",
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
    name="icloud_calendar_update_event",
    function=icloud_calendar_update_event,
    description=(
        "Changes an iCloud event's subject, times, attendees, description, or location, and "
        "iCloud emails attendees the update. Omitted fields stay unchanged; attendees replaces "
        "the whole list. Set start and end together. On a repeating event this changes only "
        "the occurrence the reference names, never the series or how it repeats. An all-day "
        "event stays all day."
    ),
    provider="icloud_calendar",
    label="Update iCloud Event",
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
    approval_display_args=partial(write_display_args, UpdateEventInput),
    approval_input_model=UpdateEventInput,
    presentation=ToolPresentation(
        icon="icloud_calendar",
        running_label="Updating iCloud Event",
        completed_label="Updated iCloud Event",
        failed_label="Couldn't Update iCloud Event",
        approval_title="Update iCloud Event",
        approve_label="Approve & Send",
        approval_prompt="iCloud emails attendees the update when you approve.",
        arg_fields=(
            ToolFieldPresentation(
                key="event",
                label="Event",
                format="entity",
                editable=True,
                entity_kind="icloud_event",
            ),
            ToolFieldPresentation(
                key="subject",
                label="Subject",
                format="text",
                editable=True,
                secondary=True,
                width="full",
            ),
            ToolFieldPresentation(
                key="start",
                label="Start",
                format="datetime",
                editable=True,
                secondary=True,
                width="third",
            ),
            ToolFieldPresentation(
                key="end",
                label="End",
                format="datetime",
                editable=True,
                secondary=True,
                width="third",
            ),
            ToolFieldPresentation(
                key="time_zone",
                label="Time Zone",
                format="text",
                editable=True,
                secondary=True,
                width="third",
            ),
            ToolFieldPresentation(
                key="attendees", label="Attendees", format="list", editable=True, secondary=True
            ),
            ToolFieldPresentation(
                key="location",
                label="Location",
                format="text",
                editable=True,
                secondary=True,
                width="half",
            ),
            ToolFieldPresentation(
                key="description",
                label="Description",
                format="multiline",
                editable=True,
                secondary=True,
                width="half",
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
