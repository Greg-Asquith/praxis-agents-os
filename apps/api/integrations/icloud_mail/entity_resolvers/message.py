# apps/api/integrations/icloud_mail/entity_resolvers/message.py

"""iCloud Mail message lookup for shared runtime entity selectors."""

import asyncio
from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from core.exceptions.integration import IntegrationNotFoundError
from services.agents.runtime.untrusted import untrusted_content_text
from services.integrations.entity_references import (
    EntityChoice,
    EntityResolverDefinition,
    EntityResolverPage,
)

from ..client import ImapSession
from ..folders import encode_folder_name
from ..operations.search_messages import SearchFilters, message_summaries, search_messages
from ..references import ICloudMailMessageReference
from ..tools.utils import ICLOUD_MAIL_BINDING, client_for_connection

MAX_SEARCH_CHOICES = 25


def _choice(entry, folder: str, uidvalidity: int, message: dict[str, Any]) -> EntityChoice:
    subject = untrusted_content_text(message["subject"]) or "(no subject)"
    sender = untrusted_content_text(message["sender"]["address"])
    received_at = message["received_at"]
    return EntityChoice.from_reference(
        ICloudMailMessageReference(
            mailbox_id=entry.external_id,
            folder=folder,
            uidvalidity=uidvalidity,
            uid=message["uid"],
            label=subject[:500],
            description=" · ".join(value for value in (sender, received_at) if value) or None,
            scope_label=entry.display_name,
            sender=sender[:500] or None,
            date=received_at,
        ),
        icon="icloud_mail",
    )


async def _client(ctx, entry):
    return await client_for_connection(
        ctx.db,
        connection_id=entry.connection_id,
        actor=ctx.actor,
        workspace=ctx.workspace,
        login_form=entry.permissions_metadata.get("login_form"),
    )


async def search_icloud_mail_messages(ctx, search, _dependent_args, page_size, cursor):
    try:
        offset = max(int(cursor or "0"), 0)
    except ValueError:
        offset = 0
    term = search.strip()
    filters = SearchFilters(text=term if len(term) >= 2 and term.isascii() else None)

    async def search_entry(entry) -> list[EntityChoice]:
        result = await search_messages(
            await _client(ctx, entry),
            folder="INBOX",
            filters=filters,
            before_uid=None,
            limit=MAX_SEARCH_CHOICES,
        )
        return [
            _choice(entry, result["folder"], result["uidvalidity"], message)
            for message in result["messages"]
        ]

    entries = ctx.active_context.compatible_entries(ICLOUD_MAIL_BINDING)
    choices = [
        choice
        for entry_choices in await asyncio.gather(*(search_entry(entry) for entry in entries))
        for choice in entry_choices
    ][:MAX_SEARCH_CHOICES]
    return EntityResolverPage(
        choices=tuple(choices[offset : offset + page_size]),
        next_cursor=str(offset + page_size) if len(choices) > offset + page_size else None,
    )


async def resolve_icloud_mail_messages(ctx, values: Sequence[Any], _dependent_args):
    entries_by_mailbox: dict[str, list[Any]] = defaultdict(list)
    for entry in ctx.active_context.compatible_entries(ICLOUD_MAIL_BINDING):
        entries_by_mailbox[entry.external_id].append(entry)
    grouped: dict[tuple[str, str, int], list[int]] = defaultdict(list)
    for value in list(values)[:25]:
        try:
            reference = ICloudMailMessageReference.model_validate(value)
        except ValueError:
            continue
        if len(entries_by_mailbox.get(reference.mailbox_id, ())) == 1:
            key = (reference.mailbox_id, reference.folder, reference.uidvalidity)
            grouped[key].append(reference.uid)

    choices: list[EntityChoice] = []
    for (mailbox_id, folder, uidvalidity), uids in grouped.items():
        entry = entries_by_mailbox[mailbox_id][0]

        def hydrate(session: ImapSession, folder=folder, uidvalidity=uidvalidity, uids=uids):
            # A rebuilt folder makes every stale reference unavailable, not a failure.
            if session.examine(encode_folder_name(folder)) != uidvalidity:
                return []
            return message_summaries(session, folder, uidvalidity, sorted(set(uids)))

        try:
            messages = await (await _client(ctx, entry)).run("resolve_messages", hydrate)
        except IntegrationNotFoundError:
            continue
        choices.extend(_choice(entry, folder, uidvalidity, message) for message in messages)
    return tuple(choices)


ICLOUD_MAIL_MESSAGE_RESOLVER = EntityResolverDefinition(
    entity_kind="icloud_mail_message",
    reference_type=ICloudMailMessageReference,
    search=search_icloud_mail_messages,
    resolve=resolve_icloud_mail_messages,
    max_page_size=20,
    requires_active_context=True,
    provider_key="icloud_mail",
)
