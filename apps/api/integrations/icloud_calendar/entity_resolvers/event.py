# apps/api/integrations/icloud_calendar/entity_resolvers/event.py

"""Resolves iCloud event choices within the selected calendars."""

from collections import Counter
from datetime import datetime, timedelta

from core.exceptions.integration import IntegrationNotFoundError
from services.agents.runtime.untrusted import untrusted_content_text
from services.integrations.entity_references import (
    EntityChoice,
    EntityResolverDefinition,
    EntityResolverPage,
)

from ..operations.events import is_event_href, list_events, read_event
from ..references import ICloudEventReference
from ..tools.utils import (
    ICLOUD_CALENDAR_BINDING,
    client_for_connection,
    collection_url,
    event_reference,
    hide_private,
    list_zone,
)

MAX_CHOICES = 25
SEARCH_DAYS = 30


def _choice(entry, event: dict) -> EntityChoice:
    reference = event_reference(entry, event)
    when = event["start"][:16].replace("T", " ")
    title = untrusted_content_text(event["subject"]) or "(No subject)"
    return EntityChoice.from_reference(
        reference.model_copy(update={"label": title[:500], "description": when}),
        icon="icloud_calendar",
    )


def _unique_entries(ctx):
    entries = ctx.active_context.compatible_entries(ICLOUD_CALENDAR_BINDING)
    counts = Counter(entry.external_id for entry in entries)
    return [entry for entry in entries if counts[entry.external_id] == 1]


async def _client(ctx, entry):
    return await client_for_connection(
        ctx.db, connection_id=entry.connection_id, actor=ctx.actor, workspace=ctx.workspace
    )


async def search_events(ctx, search, _dependent_args, page_size, cursor):
    try:
        offset = max(0, min(int(cursor or "0"), MAX_CHOICES))
    except ValueError:
        offset = 0
    choices: list[EntityChoice] = []
    for entry in _unique_entries(ctx):
        if len(choices) >= MAX_CHOICES:
            break
        zone = list_zone(entry, None)
        now = datetime.now(zone)
        events = await list_events(
            await _client(ctx, entry),
            collection_url=collection_url(entry),
            start=now,
            end=now + timedelta(days=SEARCH_DAYS),
            zone=zone,
            query=search.strip() or None,
            limit=MAX_CHOICES,
            hide_private=hide_private(entry),
        )
        choices.extend(_choice(entry, event) for event in events)
    choices = choices[:MAX_CHOICES]
    return EntityResolverPage(
        choices=tuple(choices[offset : offset + page_size]),
        next_cursor=str(offset + page_size) if len(choices) > offset + page_size else None,
    )


async def resolve_events(ctx, values, _dependent_args):
    entries = {entry.external_id: entry for entry in _unique_entries(ctx)}
    choices = []
    for value in values[:MAX_CHOICES]:
        try:
            reference = ICloudEventReference.model_validate(value)
        except ValueError:
            continue
        entry = entries.get(reference.calendar_id)
        if entry is None or not is_event_href(reference.href, reference.calendar_id):
            continue
        try:
            event = await read_event(
                await _client(ctx, entry),
                collection_url=collection_url(entry),
                href=reference.href,
                uid=reference.uid,
                recurrence_id=reference.recurrence_id,
                zone=list_zone(entry, None),
                hide_private=hide_private(entry),
            )
        except IntegrationNotFoundError:
            continue
        choices.append(_choice(entry, event))
    return tuple(choices)


ICLOUD_EVENT_RESOLVER = EntityResolverDefinition(
    entity_kind="icloud_event",
    reference_type=ICloudEventReference,
    search=search_events,
    resolve=resolve_events,
    max_page_size=20,
    requires_active_context=True,
    provider_key="icloud_calendar",
)
