# apps/api/integrations/microsoft_teams/entity_resolvers/meeting.py

"""Resolves Teams meeting choices within the selected accounts."""

from collections import Counter
from datetime import UTC, datetime, timedelta

from core.exceptions.integration import IntegrationNotFoundError
from services.integrations.entity_references import (
    EntityChoice,
    EntityResolverDefinition,
    EntityResolverPage,
)
from services.integrations.http import IntegrationRequestPolicy

from ..operations.utils import (
    event_path,
    local_time,
    object_payload,
    teams_join_url,
    text,
    zone_header,
)
from ..references import TeamsMeetingReference
from ..tools.utils import TEAMS_ACCOUNT_BINDING, teams_client_for_principal

MAX_CHOICES = 25
SEARCH_DAYS = 30
_SELECT = "id,subject,start,onlineMeeting,isCancelled"


def _choice(entry, event: dict) -> EntityChoice:
    start = local_time(event.get("start"))
    return EntityChoice.from_reference(
        TeamsMeetingReference(
            account_id=entry.external_id,
            event_id=event["id"],
            start=start,
            label=text(event.get("subject")) or "(No subject)",
            description=f"{start.replace('T', ' ')[:16]} UTC" if start else None,
            scope_label=entry.display_name[:500],
        ),
        icon="microsoft_teams",
    )


def _unique_entries(ctx):
    entries = ctx.active_context.compatible_entries(TEAMS_ACCOUNT_BINDING)
    counts = Counter(entry.external_id for entry in entries)
    return [entry for entry in entries if counts[entry.external_id] == 1]


async def search_meetings(ctx, search, _dependent_args, page_size, cursor):
    try:
        offset = max(0, min(int(cursor or "0"), MAX_CHOICES))
    except ValueError:
        offset = 0
    needle = search.strip().casefold()
    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    choices = []
    for entry in _unique_entries(ctx):
        if len(choices) >= MAX_CHOICES:
            break
        client = await teams_client_for_principal(
            ctx.db, actor=ctx.actor, workspace=ctx.workspace, entry=entry
        )
        events = await client.paginate(
            "/me/calendarView",
            operation="resolve_meeting",
            params={
                "startDateTime": f"{(now - timedelta(days=SEARCH_DAYS)).isoformat()}Z",
                "endDateTime": f"{now.isoformat()}Z",
                "$select": _SELECT,
                "$orderby": "start/dateTime",
                "$top": 100,
            },
            headers=zone_header("UTC"),
            max_items=500,
            max_pages=5,
        )
        # A transcript belongs to a meeting that happened, so the latest come first.
        choices.extend(
            _choice(entry, event)
            for event in reversed(events)
            if text(event.get("id"), 512)
            and teams_join_url(event)
            and event.get("isCancelled") is not True
            and needle in text(event.get("subject")).casefold()
        )
    choices = choices[:MAX_CHOICES]
    return EntityResolverPage(
        choices=tuple(choices[offset : offset + page_size]),
        next_cursor=str(offset + page_size) if len(choices) > offset + page_size else None,
    )


async def resolve_meetings(ctx, values, _dependent_args):
    entries = _unique_entries(ctx)
    choices = []
    for value in values[:MAX_CHOICES]:
        try:
            reference = TeamsMeetingReference.model_validate(value)
        except ValueError:
            continue
        entry = next((item for item in entries if item.external_id == reference.account_id), None)
        if entry is None:
            continue
        client = await teams_client_for_principal(
            ctx.db, actor=ctx.actor, workspace=ctx.workspace, entry=entry
        )
        try:
            event = object_payload(
                await client.get(
                    event_path(reference.event_id),
                    operation="resolve_meeting",
                    policy=IntegrationRequestPolicy.READ,
                    params={"$select": _SELECT},
                    headers=zone_header("UTC"),
                ),
                operation="resolve_meeting",
            )
        except IntegrationNotFoundError:
            continue
        if teams_join_url(event):
            choices.append(_choice(entry, {**event, "id": reference.event_id}))
    return tuple(choices)


TEAMS_MEETING_RESOLVER = EntityResolverDefinition(
    entity_kind="teams_meeting",
    reference_type=TeamsMeetingReference,
    search=search_meetings,
    resolve=resolve_meetings,
    max_page_size=20,
    requires_active_context=True,
    provider_key="microsoft_teams",
)
