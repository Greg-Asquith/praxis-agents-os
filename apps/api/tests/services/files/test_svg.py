# apps/api/tests/services/files/test_svg.py

"""SVG cleaning and the storage boundaries that require it."""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from core.settings import settings
from services.files import create_file_upload
from services.files.create_file_with_revision import create_file_with_revision
from services.files.domain import FileUploadRequest
from services.files.revision_actor import FileRevisionActor
from services.files.svg import clean_svg
from tests.factories import build_user, build_workspace, build_workspace_membership
from tests.support.storage import reset_storage_provider_cache

_HOSTILE = b"""<?xml version="1.0"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
     viewBox="0 0 200 100" onload="alert(1)" xml:base="https://evil.example/">
  <script>alert(1)</script>
  <style>@import url(https://evil.example/x.css);</style>
  <g id="headline" onclick="steal()"><text x="10" y="20" style="fill:#fff">Sale</text></g>
  <a href="javascript:alert(1)"><rect width="10" height="10"/></a>
  <foreignObject><body xmlns="http://www.w3.org/1999/xhtml">x</body></foreignObject>
  <image href="https://evil.example/pixel.png" width="5" height="5"/>
  <image href="data:image/svg+xml;base64,PHN2Zz4=" width="5" height="5"/>
  <image xlink:href="data:image/png;base64,iVBORw0KGgo=" width="5" height="5"/>
  <rect fill="url(#fade)" style="background:url(https://evil.example/t.gif)" width="5" height="5"/>
  <rect style="fill:image('https://evil.example/i.png')" width="5" height="5"/>
  <text>two&#13;lines</text>
  <use xlink:href="https://evil.example/sprite.svg#a"/>
  <animate attributeName="href" to="javascript:alert(1)"/>
  <linearGradient id="fade"><stop offset="0" stop-color="red"/></linearGradient>
</svg>"""


@pytest.fixture
def local_storage(tmp_path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(settings, "STORAGE_PROVIDER", "local_fs")
    monkeypatch.setattr(settings, "LOCAL_STORAGE_ROOT", str(tmp_path))
    monkeypatch.setattr(settings, "APP_BASE_URL", "http://testserver")
    reset_storage_provider_cache()
    yield
    reset_storage_provider_cache()


def test_cleaning_removes_everything_that_runs_or_loads_and_keeps_the_drawing() -> None:
    cleaned, width, height = clean_svg(_HOSTILE)
    text = cleaned.decode()

    for removed in ("script", "onload", "onclick", "style>", "javascript", "foreignObject"):
        assert removed not in text
    for removed in ("evil.example", "image/svg+xml", "animate", "<a "):
        assert removed not in text
    assert '<g id="headline"><text x="10" y="20" style="fill:#fff">Sale</text></g>' in text
    assert "data:image/png;base64,iVBORw0KGgo=" in text
    assert 'fill="url(#fade)"' in text
    assert (width, height) == (200, 100)
    # Storage refuses anything cleaning would change, so a second pass must change nothing.
    assert clean_svg(cleaned)[0] == cleaned


@pytest.mark.parametrize(
    "content",
    [
        b"<html xmlns='http://www.w3.org/1999/xhtml'><script>1</script></html>",
        b'<!DOCTYPE svg [<!ENTITY x "boom">]><svg xmlns="http://www.w3.org/2000/svg">&x;</svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><rect/></svg>',
        # Serialising recurses once per level, so deep nesting has to stop here.
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1">'
        + b"<g>" * 2000
        + b"</g>" * 2000
        + b"</svg>",
    ],
    ids=["not-svg", "entity", "no-size", "too-deep"],
)
def test_content_that_is_not_a_sized_svg_is_refused(content: bytes) -> None:
    with pytest.raises(AppValidationError):
        clean_svg(content)


@pytest.mark.asyncio
async def test_an_uncleaned_svg_never_reaches_storage(
    db_session: AsyncSession, local_storage: None
) -> None:
    user = build_user(email=f"svg-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"svg-{uuid4().hex[:8]}")
    membership = build_workspace_membership(workspace_id=workspace.id, user_id=user.id)
    db_session.add_all([user, workspace, membership])
    await db_session.flush()

    with pytest.raises(AppValidationError, match="can't be stored"):
        await create_file_with_revision(
            db_session,
            workspace=workspace,
            name="logo.svg",
            content=_HOSTILE,
            content_type="image/svg+xml",
            extension=".svg",
            actor=FileRevisionActor(user_id=user.id),
        )
    # An upload goes straight to storage, where nothing could clean it.
    with pytest.raises(AppValidationError, match="can't be uploaded"):
        await create_file_upload(
            db_session,
            actor=user,
            workspace=workspace,
            membership=membership,
            payload=FileUploadRequest(
                filename="logo.svg", content_type="image/svg+xml", size_bytes=len(_HOSTILE)
            ),
        )
