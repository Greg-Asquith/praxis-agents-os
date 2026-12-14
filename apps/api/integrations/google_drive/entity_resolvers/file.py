# apps/api/integrations/google_drive/entity_resolvers/file.py

"""Searches and resolves Google Drive file references for approval and edit cards."""

from core.exceptions.integration import IntegrationNotFoundError, IntegrationValidationError
from services.integrations.entity_references import (
    EntityChoice,
    EntityResolverDefinition,
    EntityResolverPage,
)

from ..client import call_drive_tool, drive_client_for_principal
from ..operations.list_recent_files import list_recent_files
from ..operations.search_files import search_files
from ..operations.utils import file_item
from ..references import GoogleDriveFileReference
from ..tools.utils import DRIVE_BINDING

MAX_CHOICES = 25


async def search_drive_files(ctx, search, _dependent_args, page_size, _cursor):
    # Each lookup spends Drive's daily request cap, so the picker reads one page per account.
    query = search.strip()[:200]
    choices: list[EntityChoice] = []
    for entry in ctx.active_context.compatible_entries(DRIVE_BINDING):
        if len(choices) >= MAX_CHOICES:
            break
        client = drive_client_for_principal(
            ctx.db, actor=ctx.actor, workspace=ctx.workspace, entry=entry
        )
        limit = MAX_CHOICES - len(choices)
        page = (
            await search_files(
                client, account_id=entry.external_id, text=query, file_type="any", limit=limit
            )
            if query
            else await list_recent_files(client, account_id=entry.external_id, limit=limit)
        )
        choices.extend(_choice(entry, file) for file in page["files"])
    return EntityResolverPage(choices=tuple(choices[: max(1, min(page_size, MAX_CHOICES))]))


async def resolve_drive_files(ctx, values, _dependent_args):
    entries = ctx.active_context.compatible_entries(DRIVE_BINDING)
    choices = []
    for value in values[:MAX_CHOICES]:
        try:
            reference = GoogleDriveFileReference.model_validate(value)
        except ValueError:
            continue
        matching = [entry for entry in entries if entry.external_id == reference.account_id]
        if len(matching) != 1:
            continue
        entry = matching[0]
        client = drive_client_for_principal(
            ctx.db, actor=ctx.actor, workspace=ctx.workspace, entry=entry
        )
        try:
            metadata = await call_drive_tool(
                client,
                "get_file_metadata",
                {"fileId": reference.file_id, "excludeContentSnippets": True},
                operation="resolve_file",
            )
            file = file_item(metadata, account_id=entry.external_id, operation="resolve_file")
        except (IntegrationNotFoundError, IntegrationValidationError):
            continue
        if file["reference"].file_id != reference.file_id:
            continue
        choices.append(_choice(entry, file))
    return tuple(choices)


def _choice(entry, file: dict) -> EntityChoice:
    name = file["name"].content or "Google Drive file"
    return EntityChoice.from_reference(
        file["reference"].model_copy(
            update={
                "label": name,
                "scope_label": entry.display_name[:500],
                "description": file["file_type"],
            }
        ),
        icon="google_drive",
    )


GOOGLE_DRIVE_FILE_RESOLVER = EntityResolverDefinition(
    entity_kind="google_drive_file",
    reference_type=GoogleDriveFileReference,
    search=search_drive_files,
    resolve=resolve_drive_files,
    max_page_size=MAX_CHOICES,
    max_exact_values=MAX_CHOICES,
    requires_active_context=True,
    provider_key="google_drive",
)
