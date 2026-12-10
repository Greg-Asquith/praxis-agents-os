# apps/api/integrations/icloud_calendar/tools/create_event.py

"""Create an iCloud event through the shared approval and audit runtime."""

from datetime import UTC, datetime
from functools import partial
from typing import Annotated
from urllib.parse import urljoin, urlsplit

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

from ..operations.writes import CalendarWriteState, EventFields, create_event, new_event
from ..references import ICloudCalendarReference
from .mutations import CreateEventInput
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
    event_uid,
    model_input,
    pending_write_detail,
    refuse_self_invite,
    select_calendar_entry,
    write_display_args,
)

type LocalDateTime = Annotated[
    str,
    Field(
        min_length=10,
        max_length=32,
        description="Local date and time without a UTC offset, such as 2026-11-16T09:00:00.",
    ),
]


def _validate_args(ctx: RunContext[RuntimeDeps], **args) -> None:
    parsed = model_input(lambda: CreateEventInput.model_validate(args))
    refuse_self_invite(select_calendar_entry(ctx.deps, parsed.calendar), parsed.attendees)


async def icloud_calendar_create_event(
    ctx: RunContext[RuntimeDeps],
    subject: Annotated[str, Field(min_length=1, max_length=255)],
    start: LocalDateTime,
    end: LocalDateTime,
    time_zone: TimeZone = None,
    attendees: Annotated[
        list[str] | None,
        Field(max_length=100, description="Attendee email addresses. Each receives an invitation."),
    ] = None,
    description: Annotated[str, Field(max_length=20_000)] = "",
    location: Annotated[str, Field(max_length=255)] = "",
    is_all_day: Annotated[
        bool, Field(description="Start and end at midnight on the first and following day.")
    ] = False,
    calendar: Annotated[
        ICloudCalendarReference | None,
        Field(description="Calendar for the event. Defaults to the only writable one selected."),
    ] = None,
) -> dict:
    args = model_input(
        lambda: CreateEventInput(
            subject=subject,
            start=start,
            end=end,
            time_zone=time_zone,
            attendees=attendees,
            description=description,
            location=location,
            is_all_day=is_all_day,
            calendar=calendar,
        )
    )
    shown = approved_default(ctx, "calendar", args.calendar)
    entry = select_calendar_entry(
        ctx.deps,
        model_input(lambda: ICloudCalendarReference.model_validate(shown)) if shown else None,
    )
    zone = list_zone(entry, requested_zone(approved_default(ctx, "time_zone", args.time_zone)))
    uid = event_uid(ctx)

    async def operation(entry):
        url = urljoin(collection_url(entry), f"{uid}.ics")
        state = CalendarWriteState(action="create", href=urlsplit(url).path, uid=uid)

        async def prepare() -> PreparedIntegrationWrite:
            client = await calendar_client(ctx, entry)
            fields = EventFields(
                subject=args.subject,
                start=event_time(args.start, zone, all_day=args.is_all_day, field="start"),
                end=event_time(args.end, zone, all_day=args.is_all_day, field="end"),
                attendees=args.attendees or [],
                description=args.description,
                location=args.location,
            )
            ics = new_event(uid=uid, fields=fields, account=account(entry), now=datetime.now(UTC))
            pending = pending_write_detail(
                entry,
                action="create",
                fields={
                    "attendee_count": len(args.attendees or []),
                    "start": args.start,
                    "end": args.end,
                    "time_zone": zone.key,
                    "is_all_day": args.is_all_day,
                    "uid": uid,
                },
            )

            async def mutate() -> None:
                await create_event(client, state=state, url=url, ics=ics)

            return PreparedIntegrationWrite(pending, mutate)

        callbacks = CalendarWriteCallbacks(entry, state, prepare)
        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="icloud_calendar_create_event",
            operation="create_event",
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
    name="icloud_calendar_create_event",
    function=icloud_calendar_create_event,
    description=(
        "Creates an event in one selected iCloud calendar you can edit. iCloud emails an "
        "invitation to every attendee. Times are local to time_zone, which defaults to the "
        "calendar's zone."
    ),
    provider="icloud_calendar",
    label="Create iCloud Event",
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
    approval_display_args=partial(write_display_args, CreateEventInput),
    approval_input_model=CreateEventInput,
    presentation=ToolPresentation(
        icon="icloud_calendar",
        running_label="Creating iCloud Event",
        completed_label="Created iCloud Event",
        failed_label="Couldn't Create iCloud Event",
        approval_title="Create iCloud Event",
        approve_label="Approve & Send",
        approval_prompt="iCloud emails an invitation to every attendee when you approve.",
        arg_fields=(
            ToolFieldPresentation(
                key="subject", label="Subject", format="text", editable=True, width="full"
            ),
            ToolFieldPresentation(
                key="start", label="Start", format="datetime", editable=True, width="third"
            ),
            ToolFieldPresentation(
                key="end", label="End", format="datetime", editable=True, width="third"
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
            ToolFieldPresentation(
                key="calendar",
                label="Calendar",
                format="entity",
                editable=True,
                secondary=True,
                entity_kind="icloud_calendar",
                width="half",
            ),
            ToolFieldPresentation(
                key="is_all_day", label="All Day", format="boolean", editable=True, secondary=True
            ),
        ),
        result_fields=RESULTS_FIELD,
    ),
)
