# apps/api/integrations/icloud_calendar/tools/read_event.py

"""Read one iCloud event or occurrence."""

from typing import Annotated

from pydantic import Field
from pydantic_ai import RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EGRESS_PROVIDER_QUERY,
    TOOL_POLICY_AUTO,
    RuntimeToolDefinition,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.integrations.context.targeted import run_context_targets
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)

from ..operations.events import read_event
from ..references import ICloudEventReference
from .schemas import EventOutput
from .utils import (
    ICLOUD_CALENDAR_BINDING,
    RESULTS_FIELD,
    TIME_ZONE_FIELD,
    TimeZone,
    bounded_output,
    calendar_client,
    collection_url,
    event_entry,
    event_result,
    hide_private,
    list_zone,
    requested_zone,
)


# The Field description keeps the `event` wrapper in the model-facing schema.
async def icloud_calendar_read_event(
    ctx: RunContext[RuntimeDeps],
    event: Annotated[
        ICloudEventReference,
        Field(description="Scoped iCloud event reference returned by list events."),
    ],
    time_zone: TimeZone = None,
) -> dict:
    zone = list_zone(event_entry(ctx.deps, event), requested_zone(time_zone))

    async def operation(entry, references):
        reference: ICloudEventReference = references[0]

        async def execute():
            result = await read_event(
                await calendar_client(ctx, entry),
                collection_url=collection_url(entry),
                href=reference.href,
                uid=reference.uid,
                recurrence_id=reference.recurrence_id,
                zone=zone,
                hide_private=hide_private(entry),
            )
            return IntegrationAuditOutcome(
                event_result(entry, result) | {"time_zone": zone.key},
                external_ref=reference.provider_entity_id,
            )

        return await run_audited_integration_operation(
            ctx,
            entry,
            tool_name="icloud_calendar_read_event",
            operation="read_event",
            execute=execute,
        )

    return bounded_output(
        await run_context_targets(
            ctx, binding=ICLOUD_CALENDAR_BINDING, references=[event], operation=operation
        )
    )


DEFINITION = RuntimeToolDefinition(
    name="icloud_calendar_read_event",
    function=icloud_calendar_read_event,
    description=(
        "Reads an iCloud event using its reference from list events: the description (up to "
        "20,000 characters), up to 100 attendees with their responses, and how it repeats."
    ),
    provider="icloud_calendar",
    label="Read iCloud Event",
    code_eligible=True,
    effect=TOOL_EFFECT_READ,
    egress=TOOL_EGRESS_PROVIDER_QUERY,
    default_policy=TOOL_POLICY_AUTO,
    takes_ctx=True,
    timeout=60,
    output_model=EventOutput,
    integration_binding=ICLOUD_CALENDAR_BINDING,
    presentation=ToolPresentation(
        icon="icloud_calendar",
        running_label="Reading iCloud event",
        completed_label="Read iCloud event",
        failed_label="Couldn't Read iCloud Event",
        arg_fields=(
            ToolFieldPresentation(
                key="event", label="Event", format="entity", entity_kind="icloud_event"
            ),
            TIME_ZONE_FIELD,
        ),
        result_fields=RESULTS_FIELD,
    ),
)
