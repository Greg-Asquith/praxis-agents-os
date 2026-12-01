# apps/api/tests/integrations/sharepoint/test_knowledge_source.py

"""SharePoint Knowledge Base source adapter contracts."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx2
import pytest

from core.exceptions.integration import IntegrationValidationError
from core.settings import settings
from integrations.sharepoint import knowledge_source as source_module
from integrations.sharepoint.knowledge_source import (
    browse_sources,
    fetch_source,
    parse_source,
    preview_source,
)
from integrations.sharepoint.settings import sharepoint_settings
from services.integrations.plugin import KnowledgeSourceAccessLostError
from tests.integrations.sharepoint.support import DOWNLOAD_URL, file_metadata, fixture, graph

LIBRARY_URL = "https://example.sharepoint.com/sites/Finance/Documents"
RESOURCE = SimpleNamespace(external_id="drive", permissions_metadata={"web_url": LIBRARY_URL})


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
    monkeypatch.setattr(
        "services.integrations.microsoft_graph.client._resolve_host",
        AsyncMock(return_value=("8.8.8.8",)),
    )
    monkeypatch.setattr(settings, "INTEGRATIONS_HTTP_RETRY_MAX_ATTEMPTS", 1)


async def _call(monkeypatch, handler, operation, *args, **kwargs):
    async with graph(handler) as client:
        monkeypatch.setattr(source_module, "_client", lambda _db, _connection: client)
        return await operation(object(), object(), RESOURCE, *args, **kwargs)


async def test_link_to_a_library_that_isnt_connected_is_rejected(monkeypatch):
    other = {**file_metadata(), "parentReference": {"driveId": "other-drive"}}
    reference = parse_source("https://example.sharepoint.com/sites/Sales/Shared/notes.txt")

    with pytest.raises(IntegrationValidationError) as raised:
        await _call(
            monkeypatch, lambda _: httpx2.Response(200, json=other), preview_source, reference
        )

    assert raised.value.error_code == "library_not_selected"


async def test_unchanged_ctag_returns_not_modified_without_a_download(monkeypatch):
    requests = []

    def handler(request):
        requests.append(request.url)
        return httpx2.Response(200, json={**file_metadata(), "cTag": '"c:content-1"'})

    document = await _call(monkeypatch, handler, fetch_source, "file", content_tag='"c:content-1"')

    assert document.not_modified is True
    assert document.content_tag == '"c:content-1"'
    assert [url.path for url in requests] == ["/v1.0/drives/drive/items/file"]


async def test_changed_file_downloads_and_hides_the_download_url(monkeypatch):
    def handler(request):
        if request.url.host == "graph.microsoft.com":
            return httpx2.Response(200, json={**file_metadata(), "cTag": '"c:content-2"'})
        return httpx2.Response(200, content=b"Q")

    document = await _call(monkeypatch, handler, fetch_source, "file", content_tag='"c:content-1"')

    assert document.not_modified is False
    assert document.markdown == "Q"
    assert document.content_tag == '"c:content-2"'
    assert "PRIVATE_DOWNLOAD_SECRET" not in repr(document)
    assert DOWNLOAD_URL not in repr(document)


@pytest.mark.parametrize(
    "status,code,error_code",
    [(404, "itemNotFound", "access_lost"), (423, "resourceLocked", "protected")],
)
async def test_definitive_failures_map_to_access_loss(monkeypatch, status, code, error_code):
    response = httpx2.Response(status, json={"error": {"code": code}})

    with pytest.raises(KnowledgeSourceAccessLostError) as raised:
        await _call(monkeypatch, lambda _: response, fetch_source, "file", content_tag=None)

    assert raised.value.error_code == error_code


async def test_file_over_the_download_limit_fails_with_a_stable_code(monkeypatch):
    too_large = file_metadata(size=sharepoint_settings.SHAREPOINT_FILE_MAX_DOWNLOAD_BYTES + 1)

    with pytest.raises(IntegrationValidationError) as raised:
        await _call(
            monkeypatch,
            lambda _: httpx2.Response(200, json=too_large),
            fetch_source,
            "file",
            content_tag=None,
        )

    assert raised.value.error_code == "too_large"


async def test_browse_hides_unsupported_files_and_keeps_only_the_page_token(monkeypatch):
    file, folder = fixture("children.json")["value"]
    image = {**file, "id": "image", "file": {"mimeType": "application/x-msdownload"}}
    requests = []

    def handler(request):
        requests.append(request.url)
        return httpx2.Response(
            200,
            json={
                "value": [file, folder, image],
                "@odata.nextLink": (
                    "https://graph.microsoft.com/v1.0/drives/drive/items/folder/children"
                    "?$top=2&$skiptoken=page-2"
                ),
            },
        )

    page = await _call(
        monkeypatch,
        handler,
        browse_sources,
        {"drive_id": "drive", "item_id": "folder"},
        "page-1",
        2,
    )

    assert [(item.external_id, item.importable, item.browsable) for item in page.items] == [
        ("file", True, False),
        ("folder", False, True),
    ]
    assert page.hidden_count == 1
    assert page.next_cursor == "page-2"
    assert requests[0].params["$skiptoken"] == "page-1"


async def test_browse_rejects_a_folder_in_a_library_that_isnt_connected(monkeypatch):
    def handler(request):
        raise AssertionError(f"Unexpected Graph request: {request.url}")

    with pytest.raises(IntegrationValidationError) as raised:
        await _call(
            monkeypatch,
            handler,
            browse_sources,
            {"drive_id": "other-drive", "item_id": "folder"},
            None,
            50,
        )

    assert raised.value.error_code == "library_not_selected"


async def test_browse_rejects_a_next_page_link_off_the_graph_path(monkeypatch):
    payload = {
        "value": [],
        "@odata.nextLink": "https://attacker.example/v1.0/drives/drive/root/children?$skiptoken=x",
    }

    with pytest.raises(IntegrationValidationError):
        await _call(
            monkeypatch,
            lambda _: httpx2.Response(200, json=payload),
            browse_sources,
            None,
            None,
            50,
        )
