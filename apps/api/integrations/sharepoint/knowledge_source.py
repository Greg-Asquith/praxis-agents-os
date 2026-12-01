# apps/api/integrations/sharepoint/knowledge_source.py

"""SharePoint and OneDrive Knowledge Base source adapter."""

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.integration import (
    IntegrationNotFoundError,
    IntegrationPermissionError,
    IntegrationValidationError,
)
from core.settings import settings
from models.integrations import IntegrationConnection, IntegrationResource
from services.agents.runtime.untrusted import untrusted_content_text
from services.integrations.http import IntegrationRequestPolicy
from services.integrations.microsoft_graph import MicrosoftGraphClient, graph_client_for_connection
from services.integrations.plugin import (
    IntegrationKnowledgeSourceDefinition,
    KnowledgeSourceAccessLostError,
    KnowledgeSourceDocument,
    KnowledgeSourcePreview,
    KnowledgeSourceSearchPage,
    KnowledgeSourceSearchResult,
)
from utils.document_markdown import document_content_type

from .operations.convert_item import convert_item
from .operations.get_item import get_item
from .operations.link_utils import LibraryNotSelectedError, sharepoint_url
from .operations.resolve_link import resolve_link
from .operations.search_items import search_items
from .operations.utils import (
    ITEM_SELECT,
    file_error,
    invalid_response,
    is_local_item,
    item_kind,
    item_path,
    item_result,
    object_payload,
    search_next_link,
)
from .references import SharePointDriveItemReference
from .settings import sharepoint_settings

SHAREPOINT_KNOWLEDGE_RESOURCE_TYPES = frozenset({"sharepoint_drive"})
MAX_PREVIEW_MARKDOWN_BYTES = 8 * 1024
# `kb_documents.external_id` holds 255 characters; Graph item IDs are far shorter.
_MAX_EXTERNAL_ID_CHARS = 255


def parse_source(value: str | dict[str, Any]) -> dict[str, Any]:
    """Normalises a drive item reference, or validates a link that `preview` resolves."""
    if isinstance(value, str):
        sharepoint_url(value.strip())
        return {"share_url": value.strip()}
    if not isinstance(value, Mapping) or set(value) != {"drive_id", "item_id"}:
        raise _source_validation_error()
    try:
        reference = SharePointDriveItemReference(
            drive_id=str(value["drive_id"]), item_id=str(value["item_id"])
        )
    except ValidationError as exc:
        raise _source_validation_error(original_error=exc) from exc
    return {"drive_id": reference.drive_id, "item_id": reference.item_id}


async def search_sources(
    db: AsyncSession,
    connection: IntegrationConnection,
    resource: IntegrationResource,
    query: str | None,
    limit: int,
) -> KnowledgeSourceSearchPage:
    """Returns importable files matching a query, or the library root's files without one."""
    query = query.strip() if query else ""
    if not query:
        root = await browse_sources(db, connection, resource, None, None, min(max(limit, 1), 50))
        files = tuple(item for item in root.items if item.importable)
        return KnowledgeSourceSearchPage(items=files, hidden_count=root.hidden_count)
    result = await search_items(
        _client(db, connection),
        drive_id=resource.external_id,
        query=query[:200],
        limit=min(max(limit, 1), 25),
    )
    files = [item for item in result["items"] if item["kind"] == "file"]
    sources = [_search_result(item, subtitle=_folder_path(item)) for item in files]
    return KnowledgeSourceSearchPage(
        items=tuple(source for source in sources if source is not None),
        hidden_count=sources.count(None),
    )


async def browse_sources(
    db: AsyncSession,
    connection: IntegrationConnection,
    resource: IntegrationResource,
    parent: dict[str, Any] | None,
    cursor: str | None,
    limit: int,
) -> KnowledgeSourceSearchPage:
    """Returns one page of a folder's subfolders and importable files."""
    drive_id = resource.external_id
    folder_id = None
    if parent is not None:
        reference = parse_source(parent)
        if reference.get("drive_id") != drive_id:
            raise _library_not_connected()
        folder_id = reference["item_id"]
    path = f"{item_path(drive_id, folder_id)}/children"
    params: dict[str, Any] = {"$select": ITEM_SELECT, "$top": min(max(limit, 1), 200)}
    if cursor is not None:
        params["$skiptoken"] = cursor
    payload = object_payload(
        await _client(db, connection).get(
            path, operation="browse_files", policy=IntegrationRequestPolicy.READ, params=params
        ),
        operation="browse_files",
    )
    values = payload.get("value")
    if not isinstance(values, list):
        raise invalid_response("browse_files")
    items: list[KnowledgeSourceSearchResult] = []
    hidden_count = 0
    for value in values:
        source = (
            _search_result(item_result(value, drive_id=drive_id, operation="browse_files"))
            if isinstance(value, dict)
            and is_local_item(value, drive_id)
            and item_kind(value, operation="browse_files") is not None
            else None
        )
        if source is None:
            hidden_count += 1
        else:
            items.append(source)
    return KnowledgeSourceSearchPage(
        items=tuple(items),
        next_cursor=_next_cursor(payload.get("@odata.nextLink"), path),
        hidden_count=hidden_count,
    )


async def preview_source(
    db: AsyncSession,
    connection: IntegrationConnection,
    resource: IntegrationResource,
    reference: dict[str, Any],
) -> KnowledgeSourcePreview:
    """Resolves a link if needed and returns a bounded Markdown excerpt of one file."""
    client = _client(db, connection)
    drive_id, item_id = await _resolved_item(client, resource, reference)
    with _access_loss():
        converted = await convert_item(
            client, drive_id=drive_id, item_id=item_id, max_bytes=MAX_PREVIEW_MARKDOWN_BYTES
        )
    return KnowledgeSourcePreview(
        reference={"drive_id": drive_id, "item_id": item_id},
        external_id=_external_id(item_id),
        title=_title(converted["name"]),
        url=untrusted_content_text(converted["web_url"]),
        source_updated_at=_updated_at(converted["modified_at"]),
        markdown_excerpt=converted["markdown"],
    )


async def fetch_source(
    db: AsyncSession,
    connection: IntegrationConnection,
    resource: IntegrationResource,
    external_id: str,
    *,
    content_tag: str | None,
) -> KnowledgeSourceDocument:
    """Returns one file as Markdown, or `not_modified` with one metadata request."""
    reference = parse_source({"drive_id": resource.external_id, "item_id": external_id})
    drive_id, item_id = reference["drive_id"], reference["item_id"]
    client = _client(db, connection)
    with _access_loss():
        metadata = await get_item(client, drive_id=drive_id, item_id=item_id)
        item = item_result(metadata, drive_id=drive_id, operation="fetch_knowledge_source")
        if item["size_bytes"] > sharepoint_settings.SHAREPOINT_FILE_MAX_DOWNLOAD_BYTES:
            raise file_error(
                "This file exceeds the download limit.",
                "too_large",
                operation="fetch_knowledge_source",
            )
        content_type = _importable_content_type(item)
        if content_type is None:
            raise file_error(
                "This file type can no longer be imported.",
                "unsupported_type",
                operation="fetch_knowledge_source",
            )
        current_tag = metadata.get("cTag") if isinstance(metadata.get("cTag"), str) else None
        if content_tag is not None and current_tag == content_tag:
            return _document(
                item_id,
                item,
                markdown="",
                content_tag=current_tag,
                content_type=content_type,
                not_modified=True,
            )
        converted = await convert_item(
            client, drive_id=drive_id, item_id=item_id, max_bytes=settings.KB_MAX_DOCUMENT_BYTES
        )
    if converted["limit_reached"]:
        raise file_error(
            "This file's text exceeds the Knowledge Base document limit.",
            "too_large",
            operation="fetch_knowledge_source",
        )
    return _document(
        item_id,
        converted,
        markdown=converted["markdown"],
        content_tag=current_tag,
        content_type=content_type,
    )


def _client(db: AsyncSession, connection: IntegrationConnection) -> MicrosoftGraphClient:
    return graph_client_for_connection(db, connection, expected_provider_key="sharepoint")


async def _resolved_item(
    client: MicrosoftGraphClient, resource: IntegrationResource, reference: dict[str, Any]
) -> tuple[str, str]:
    drive_id = resource.external_id
    if "share_url" not in reference:
        if reference.get("drive_id") != drive_id:
            raise _library_not_connected()
        return drive_id, reference["item_id"]
    web_url = (resource.permissions_metadata or {}).get("web_url")
    try:
        resolved = await resolve_link(
            client, url=reference["share_url"], drives={drive_id: str(web_url or "")}
        )
    except LibraryNotSelectedError:
        raise _library_not_connected() from None
    if resolved["kind"] != "file":
        raise file_error(
            "Select a file to import. To import a folder, browse to it.",
            "unsupported_type",
            operation="preview_knowledge_source",
        )
    return drive_id, resolved["reference"].item_id


@contextmanager
def _access_loss() -> Iterator[None]:
    """Maps a definitive denial, deletion, or lock to Knowledge Base access loss."""
    try:
        yield
    except (IntegrationPermissionError, IntegrationNotFoundError) as exc:
        raise _access_lost(exc, error_code="access_lost") from exc
    except IntegrationValidationError as exc:
        if exc.error_code == "locked":
            raise _access_lost(exc, error_code="protected") from exc
        raise


def _access_lost(exc: Exception, *, error_code: str) -> KnowledgeSourceAccessLostError:
    return KnowledgeSourceAccessLostError(
        "The SharePoint file is no longer accessible",
        error_code=error_code,
        provider_key="sharepoint",
        operation="read_knowledge_source",
        original_error=exc,
    )


def _search_result(
    item: dict, *, subtitle: str | None = None
) -> KnowledgeSourceSearchResult | None:
    """Returns a folder or a supported file, or None for an item that can't be imported."""
    reference = item["reference"]
    folder = item["kind"] == "folder"
    if len(reference.item_id) > _MAX_EXTERNAL_ID_CHARS:
        return None
    if not folder and _importable_content_type(item) is None:
        return None
    return KnowledgeSourceSearchResult(
        reference={"drive_id": reference.drive_id, "item_id": reference.item_id},
        external_id=reference.item_id,
        title=_title(item["name"]),
        url=untrusted_content_text(item["web_url"]),
        source_updated_at=_updated_at(item["modified_at"]),
        importable=not folder,
        browsable=folder,
        subtitle=subtitle,
    )


def _importable_content_type(item: dict) -> str | None:
    if item["kind"] != "file":
        return None
    if item["size_bytes"] > sharepoint_settings.SHAREPOINT_FILE_MAX_DOWNLOAD_BYTES:
        return None
    return document_content_type(untrusted_content_text(item["content_type"]))


def _document(
    item_id: str,
    item: dict,
    *,
    markdown: str,
    content_tag: str | None,
    content_type: str | None = None,
    not_modified: bool = False,
) -> KnowledgeSourceDocument:
    return KnowledgeSourceDocument(
        external_id=_external_id(item_id),
        title=_title(item["name"]),
        url=untrusted_content_text(item["web_url"]),
        source_updated_at=_updated_at(item["modified_at"]),
        markdown=markdown,
        content_tag=content_tag,
        content_type=content_type,
        not_modified=not_modified,
    )


def _next_cursor(next_link: object, path: str) -> str | None:
    """Keeps only the page token, so a cursor can't redirect a later request."""
    if not next_link:
        return None
    link = search_next_link(next_link, path, operation="browse_files")
    tokens = parse_qs(urlsplit(link).query).get("$skiptoken")
    if not tokens or not tokens[0]:
        raise invalid_response("browse_files")
    return tokens[0]


def _folder_path(item: dict) -> str | None:
    _, separator, folder = untrusted_content_text(item["path"]).partition("root:")
    if not separator:
        return None
    return folder.strip("/")[:500] or None


def _external_id(item_id: str) -> str:
    if len(item_id) > _MAX_EXTERNAL_ID_CHARS:
        raise invalid_response("read_knowledge_source")
    return item_id


def _title(name: object) -> str:
    return untrusted_content_text(name)[:500] or "(untitled)"


def _updated_at(value: object) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(untrusted_content_text(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _library_not_connected() -> IntegrationValidationError:
    return IntegrationValidationError(
        "This file is in a library that isn't connected.",
        provider_key="sharepoint",
        operation="parse_knowledge_source",
        error_code="library_not_selected",
    )


def _source_validation_error(
    *, original_error: Exception | None = None
) -> IntegrationValidationError:
    return IntegrationValidationError(
        "Enter a SharePoint or OneDrive file link, or select a file",
        provider_key="sharepoint",
        operation="parse_knowledge_source",
        original_error=original_error,
    )


KNOWLEDGE_SOURCE = IntegrationKnowledgeSourceDefinition(
    resource_types=SHAREPOINT_KNOWLEDGE_RESOURCE_TYPES,
    parse_source=parse_source,
    search=search_sources,
    preview=preview_source,
    fetch=fetch_source,
    browse=browse_sources,
)
