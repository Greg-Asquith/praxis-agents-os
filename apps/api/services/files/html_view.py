# apps/api/services/files/html_view.py

"""Mint and serve short-lived views that run one HTML file revision as its own page."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError, NotFoundError
from core.settings import settings
from models.files import FileRevision
from models.user import User
from models.workspace import Workspace
from services.artifacts.domain import serving_headers
from services.assets.utils import normalize_content_type
from services.audit_events import AuditAction, AuditResourceType
from services.audit_events.workspace_events import record_workspace_audit_event
from services.files.domain import FileHtmlViewGrant
from services.files.utils import file_revision_ref, get_visible_file, get_visible_file_revision
from services.storage.errors import StorageNotFoundError
from services.storage.factory import get_storage_provider
from utils.security import create_hmac_signature, derive_purpose_key, verify_hmac_signature

_SIGNATURE_VERSION = "v1"
_SIGNATURE_PURPOSE = "praxis:file-html-view-url:v1"


def _signature_key() -> str:
    root = settings.SECRET_KEY.get_secret_value().encode("utf-8")
    return derive_purpose_key(root, _SIGNATURE_PURPOSE).hex()


def _payload(*, workspace_id: UUID, file_id: UUID, revision_id: UUID, expires: int) -> str:
    return f"file-html-view:v1:{workspace_id}:{file_id}:{revision_id}:{expires}"


def _is_html(revision: FileRevision) -> bool:
    return normalize_content_type(revision.content_type) == "text/html"


async def create_file_html_view(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    workspace: Workspace,
    file_id: UUID,
    revision_id: UUID | None = None,
) -> FileHtmlViewGrant:
    """Signs a view of the current or selected HTML revision and audits it as a read."""
    file = await get_visible_file(db, workspace_id=workspace.id, file_id=file_id)
    revision = await get_visible_file_revision(
        db, workspace_id=workspace.id, file=file, revision_id=revision_id
    )
    if not _is_html(revision):
        raise AppValidationError(
            "Only HTML files open as a page",
            field="file_id",
            details={"file_id": str(file.id), "content_type": revision.content_type},
        )
    expires_at = datetime.now(UTC) + timedelta(seconds=settings.ARTIFACT_VIEW_URL_TTL_SECONDS)
    expires = int(expires_at.timestamp())
    digest = create_hmac_signature(
        _payload(
            workspace_id=workspace.id, file_id=file.id, revision_id=revision.id, expires=expires
        ),
        _signature_key(),
    )
    await record_workspace_audit_event(
        db,
        request=request,
        workspace_id=workspace.id,
        action=AuditAction.READ,
        resource_type=AuditResourceType.FILE,
        resource_id=file.id,
        actor=actor,
        details={"filename": file.name, "revision_id": str(revision.id), "source": "html_view"},
    )
    base = settings.ARTIFACT_ORIGIN or settings.APP_BASE_URL
    return FileHtmlViewGrant(
        url=(
            f"{base}/artifacts/files/{file.id}/{revision.id}"
            f"?workspace_id={workspace.id}&expires={expires}"
            f"&sig={_SIGNATURE_VERSION}.{digest}"
        ),
        expires_at=datetime.fromtimestamp(expires, tz=UTC),
    )


def require_valid_file_html_view_signature(
    *, workspace_id: UUID, file_id: UUID, revision_id: UUID, expires: int, signature: str
) -> None:
    if expires < int(datetime.now(UTC).timestamp()):
        raise NotFoundError("File not found")
    prefix, separator, digest = signature.partition(".")
    if separator != "." or prefix != _SIGNATURE_VERSION or not digest:
        raise NotFoundError("File not found")
    payload = _payload(
        workspace_id=workspace_id, file_id=file_id, revision_id=revision_id, expires=expires
    )
    if not verify_hmac_signature(payload, digest, _signature_key()):
        raise NotFoundError("File not found")


async def serve_file_html_view(
    db: AsyncSession, *, workspace_id: UUID, file_id: UUID, revision_id: UUID
) -> Response:
    """Serves the revision under the artifact sandbox once the caller has checked the signature."""
    file = await get_visible_file(db, workspace_id=workspace_id, file_id=file_id)
    revision = await get_visible_file_revision(
        db, workspace_id=workspace_id, file=file, revision_id=revision_id
    )
    if not _is_html(revision):
        raise NotFoundError("File not found")
    try:
        content = await get_storage_provider().get_object(file_revision_ref(revision))
    except StorageNotFoundError as exc:
        raise NotFoundError("File not found") from exc
    return Response(
        content=content,
        headers=serving_headers(artifact_type="html", content_type="text/html; charset=utf-8"),
    )
