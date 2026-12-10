# apps/api/integrations/icloud_calendar/tools/utils.py

"""Shared iCloud Calendar binding, credentials, time zones, and references."""

from typing import Annotated, Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field
from pydantic_ai import ModelRetry
from pydantic_core import to_json

from core.exceptions.integration import IntegrationAuthError
from core.settings import settings
from services.agents.runtime.tools.contract import IntegrationToolBinding, ToolFieldPresentation
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.context.results import serialize_fan_out_results
from services.integrations.credentials import resolve_personal_password

from ..client import PROVIDER_KEY, RECONNECT_MESSAGE, ICloudCalendarClient
from ..operations.events import NOT_FOUND_MESSAGE, is_event_href
from ..references import ICloudEventReference

ICLOUD_CALENDAR_BINDING = IntegrationToolBinding(
    provider_keys=frozenset({PROVIDER_KEY}), resource_types=frozenset({"icloud_calendar"})
)
RESULTS_FIELD = (ToolFieldPresentation(key="results", label="Calendars", format="list"),)
TIME_ZONE_FIELD = ToolFieldPresentation(
    key="time_zone", label="Time Zone", format="text", editable=True, secondary=True
)
MAX_RESULT_BYTES = 768 * 1024
TimeZone = Annotated[
    str | None,
    Field(
        max_length=64,
        description="IANA time zone, such as Europe/London. Defaults to the current time's zone.",
    ),
]


async def calendar_client(ctx, entry: ResolvedContextEntry) -> ICloudCalendarClient:
    return await client_for_connection(
        ctx.deps.db,
        connection_id=entry.connection_id,
        actor=ctx.deps.user,
        workspace=ctx.deps.workspace,
    )


async def client_for_connection(
    db, *, connection_id: UUID, actor, workspace
) -> ICloudCalendarClient:
    """Resolves the owner's app-specific password; a refusal asks them to replace it."""
    secret = await resolve_personal_password(
        db, connection_id=connection_id, actor=actor, workspace=workspace
    )
    if secret is None:
        raise IntegrationAuthError(
            RECONNECT_MESSAGE,
            provider_key=PROVIDER_KEY,
            connection_id=str(connection_id),
            operation="resolve_credential",
            error_code="reconnect_required",
        )
    return ICloudCalendarClient(
        account=secret.account,
        password=secret.password,
        connection_id=str(connection_id),
        on_rejected=secret.mark_rejected,
    )


def requested_zone(value: str | None) -> ZoneInfo | None:
    if value is None:
        return None
    try:
        return ZoneInfo(value.strip())
    except (ZoneInfoNotFoundError, ValueError):
        raise ModelRetry(
            f"{value} is not a known time zone. Use an IANA zone, such as Europe/London."
        ) from None


def list_zone(entry: ResolvedContextEntry, requested: ZoneInfo | None) -> ZoneInfo:
    """Returns the requested zone, else the calendar's own, else the zone the agent's clock uses.

    iCloud doesn't report a zone for its calendars, so the last is the usual answer.
    """
    if requested is not None:
        return requested
    recorded = entry.permissions_metadata.get("time_zone")
    try:
        return ZoneInfo(recorded if isinstance(recorded, str) else settings.TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(settings.TIMEZONE)


def collection_url(entry: ResolvedContextEntry) -> str:
    value = entry.permissions_metadata.get("collection_url")
    return value if isinstance(value, str) else ""


def hide_private(entry: ResolvedContextEntry) -> bool:
    return entry.permissions_metadata.get("shared_with_me") is True


def event_entry(deps, reference: ICloudEventReference) -> ResolvedContextEntry:
    """Returns the selected calendar holding the event, checked before any request to Apple.

    An unselected calendar and an href outside the calendar fail with the same message,
    so the answer doesn't reveal whether the event exists.
    """
    active = deps.active_context
    entries = [
        entry
        for entry in (active.compatible_entries(ICLOUD_CALENDAR_BINDING) if active else ())
        if entry.external_id == reference.calendar_id
    ]
    if len(entries) != 1 or not is_event_href(reference.href, reference.calendar_id):
        raise ModelRetry(f"{NOT_FOUND_MESSAGE} List events to find it again.")
    return entries[0]


def event_reference(entry: ResolvedContextEntry, event: dict[str, Any]) -> ICloudEventReference:
    # A fixed label keeps provider text out of the unframed reference.
    return ICloudEventReference(
        calendar_id=entry.external_id,
        href=event["href"],
        uid=event["uid"],
        recurrence_id=event["recurrence_id"],
        label="iCloud event",
        scope_label=entry.display_name[:500],
    )


def event_result(entry: ResolvedContextEntry, event: dict[str, Any]) -> dict[str, Any]:
    hidden = {"href", "uid", "recurrence_id"}
    return {key: value for key, value in event.items() if key not in hidden} | {
        "reference": event_reference(entry, event)
    }


def bounded_output(results) -> dict:
    output = {"results": serialize_fan_out_results(results)}
    if len(to_json(output)) > MAX_RESULT_BYTES:
        raise ModelRetry(
            "iCloud Calendar returned too much data. Ask for a shorter window or fewer events."
        )
    return output
