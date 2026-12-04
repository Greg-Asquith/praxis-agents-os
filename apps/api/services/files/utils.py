# apps/api/services/files/utils.py

"""Helpers specific to workspace file services."""

import logging
from pathlib import PurePosixPath
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql.elements import ColumnElement

from core.exceptions.auth import AuthorizationError
from core.exceptions.general import AppValidationError, NotFoundError
from models.files import File, FileFolder, FileRevision, FileUpload
from models.jobs import Job
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.files.domain import (
    EXTRACT_FILE_MARKDOWN_KIND,
    FileRead,
    FileRevisionRead,
    VideoMetadata,
)
from services.files.visibility import visible_file_filter, visible_file_revision_filter
from services.gemini_files import delete_gemini_file
from services.jobs.domain import IN_FLIGHT_JOB_STATUSES
from services.storage.domain import StorageBucket, make_storage_object_ref
from services.storage.factory import get_storage_provider
from services.storage.paths import safe_filename, validate_object_key
from services.storage.provider import StorageProvider
from services.workspaces.utils import EDITOR_ROLES, MANAGER_ROLES
from utils.content import ContentScope, can_manage_platform_content
from utils.digests import sha256_hex as sha256_hex, sha256_hex_stream as sha256_hex_stream
from utils.search import contains_pattern

logger = logging.getLogger(__name__)


def parse_extraction_payload_ids(payload: dict[str, Any]) -> tuple[UUID | None, UUID | None]:
    """Reads the file and revision identifiers from an extraction job."""
    try:
        file_id = UUID(str(payload.get("file_id")))
        revision_id = UUID(str(payload.get("revision_id")))
    except (TypeError, ValueError, AttributeError):
        return None, None
    return file_id, revision_id


async def lock_current_revision_file(
    db: AsyncSession, *, file_id: UUID, revision_id: UUID, workspace_id: UUID | None
) -> File | None:
    """Locks a live File until commit while the revision is still its current one."""
    return await db.scalar(
        select(File)
        .where(
            File.id == file_id,
            File.workspace_id.is_not_distinct_from(workspace_id),
            File.current_revision_id == revision_id,
            File.deleted.is_(False),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def latest_extraction_job(db: AsyncSession, revision: FileRevision) -> Job | None:
    """Returns a revision's queued or running `files.extract` job, else its most recent one."""
    return await db.scalar(
        select(Job)
        .where(
            Job.subject_id == revision.id,
            Job.workspace_id == revision.workspace_id,
            Job.kind == EXTRACT_FILE_MARKDOWN_KIND,
            Job.subject_type == "file_revision",
        )
        .order_by(Job.status.in_(IN_FLIGHT_JOB_STATUSES).desc(), Job.created_at.desc())
        .limit(1)
    )


def normalize_required_text(value: str, *, field: str = "name", max_length: int = 255) -> str:
    """Trim required labels and enforce their persisted length."""
    normalized = value.strip()
    if not normalized:
        raise AppValidationError("Value cannot be blank", field=field)
    if len(normalized) > max_length:
        raise AppValidationError(f"Value cannot exceed {max_length} characters", field=field)
    return normalized


def normalize_extension(extension: str) -> str:
    normalized = extension.strip().lower()
    if not normalized.startswith("."):
        normalized = f".{normalized}"
    return normalized


def revision_object_key(
    workspace_id: UUID,
    file_id: UUID,
    revision_id: UUID,
    extension: str,
) -> str:
    """Build the private object key for a file revision."""
    key = f"workspaces/{workspace_id}/files/{file_id}/{revision_id}{normalize_extension(extension)}"
    make_storage_object_ref(StorageBucket.PRIVATE, key)
    return key


def revision_markdown_key(workspace_id: UUID, file_id: UUID, revision_id: UUID) -> str:
    """Build the private object key for extracted revision markdown."""
    key = f"workspaces/{workspace_id}/files/{file_id}/{revision_id}.extracted.md"
    make_storage_object_ref(StorageBucket.PRIVATE, key)
    return key


def revision_transcript_key(workspace_id: UUID, file_id: UUID, revision_id: UUID) -> str:
    """Build the private object key for a video revision's transcript."""
    key = f"workspaces/{workspace_id}/files/{file_id}/{revision_id}.transcript.json"
    make_storage_object_ref(StorageBucket.PRIVATE, key)
    return key


def file_prefix(workspace_id: UUID, file_id: UUID) -> str:
    """Build the object-key prefix for all blobs belonging to a file."""
    return validate_object_key(f"workspaces/{workspace_id}/files/{file_id}")


def require_file_write_access(membership: WorkspaceMembership) -> None:
    """Require workspace write access for file mutations."""
    if membership.role not in EDITOR_ROLES:
        raise AuthorizationError(
            "Requires workspace write access",
            details={
                "allowed_roles": sorted(EDITOR_ROLES),
                "membership_id": str(membership.id),
                "membership_role": membership.role,
                "workspace_id": str(membership.workspace_id),
                "user_id": str(membership.user_id),
            },
        )


def require_file_purge_access(membership: WorkspaceMembership) -> None:
    """Require manager access for irreversible file purges."""
    if membership.role not in MANAGER_ROLES:
        raise AuthorizationError(
            "Requires workspace manager access",
            details={
                "allowed_roles": sorted(MANAGER_ROLES),
                "membership_id": str(membership.id),
                "membership_role": membership.role,
                "workspace_id": str(membership.workspace_id),
                "user_id": str(membership.user_id),
            },
        )


async def get_file_for_workspace(
    db: AsyncSession,
    *,
    workspace: Workspace,
    file_id: UUID,
    include_deleted: bool = False,
    for_update: bool = False,
) -> File:
    """Fetch one workspace file, or raise NotFoundError."""
    stmt = select(File).where(File.id == file_id, File.workspace_id == workspace.id)
    if not include_deleted:
        stmt = stmt.where(File.deleted.is_(False))
    if for_update:
        # A File already in the session would otherwise keep its pre-lock revision state.
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    file = await db.scalar(stmt)
    if file is None:
        visible = await db.scalar(
            select(File).where(File.id == file_id, visible_file_filter(workspace.id))
        )
        if visible is not None:
            require_workspace_file(visible)
        raise NotFoundError("File not found", resource_type="file", resource_id=str(file_id))
    return file


def require_workspace_file(file: File) -> None:
    """Directs changes to an independent workspace copy."""
    if file.scope == ContentScope.PLATFORM:
        raise AuthorizationError(
            "Platform files are read-only. Make a workspace copy to change this file."
        )


async def get_visible_file(db: AsyncSession, *, workspace_id: UUID, file_id: UUID) -> File:
    """Resolves a local or published platform parent under tenant visibility."""
    file = await db.scalar(
        select(File).where(File.id == file_id, visible_file_filter(workspace_id))
    )
    if file is None:
        raise NotFoundError("File not found", resource_type="file", resource_id=str(file_id))
    return file


async def get_visible_file_revision(
    db: AsyncSession, *, workspace_id: UUID, file: File, revision_id: UUID | None = None
) -> FileRevision:
    """Resolves a reviewed revision through its authorised parent."""
    selected_id = revision_id or (
        file.published_revision_id
        if file.scope == ContentScope.PLATFORM
        else file.current_revision_id
    )
    revision = await db.scalar(
        select(FileRevision).where(
            FileRevision.id == selected_id,
            FileRevision.file_id == file.id,
            visible_file_revision_filter(workspace_id),
        )
    )
    if revision is None:
        raise NotFoundError(
            "File revision not found", resource_type="file_revision", resource_id=str(selected_id)
        )
    return revision


def file_for_revision(file: File, revision: FileRevision) -> File:
    """Projects published metadata without changing the persisted draft."""
    if file.scope != ContentScope.PLATFORM:
        return file
    from services.files.contract import contract_for_content_type

    values = {column.name: getattr(file, column.name) for column in File.__table__.columns}
    values.update(
        current_revision_id=revision.id,
        published_revision_id=revision.id,
        content_type=revision.content_type,
        extension=revision.extension,
        size_bytes=revision.size_bytes,
        content_hash=revision.content_hash,
        category=contract_for_content_type(revision.content_type).category.value,
        revision_count=revision.revision_number,
        processing_status="ready",
        processing_error=None,
        processing_attempts=0,
        updated_at=revision.created_at,
    )
    return File(**values)


def file_revision_ref(revision: FileRevision, *, markdown: bool = False):
    """Carries the revision's ownership class to storage."""
    key = revision.markdown_object_key if markdown else revision.object_key
    return make_storage_object_ref(file_storage_bucket(revision.scope), key)


async def get_folder_for_workspace(
    db: AsyncSession,
    *,
    workspace: Workspace,
    folder_id: UUID,
    include_deleted: bool = False,
    for_update: bool = False,
) -> FileFolder:
    """Fetch one workspace folder, or raise NotFoundError."""
    stmt = select(FileFolder).where(
        FileFolder.id == folder_id,
        FileFolder.workspace_id == workspace.id,
    )
    if not include_deleted:
        stmt = stmt.where(FileFolder.deleted.is_(False))
    if for_update:
        stmt = stmt.with_for_update()
    folder = await db.scalar(stmt)
    if folder is None:
        raise NotFoundError(
            "File folder not found",
            resource_type="file_folder",
            resource_id=str(folder_id),
        )
    return folder


async def target_folder_id(
    db: AsyncSession,
    *,
    workspace: Workspace,
    folder_id: UUID | None,
    resolved_folder: FileFolder | None = None,
) -> UUID | None:
    """Returns the live workspace folder a new File goes in, locking it when given by id."""
    if folder_id is not None and resolved_folder is not None:
        raise ValueError("Provide folder_id or resolved_folder, not both")
    if resolved_folder is not None:
        if resolved_folder.workspace_id != workspace.id or resolved_folder.deleted:
            raise ValueError("Resolved folder must be a live folder in the target workspace")
        return resolved_folder.id
    if folder_id is not None:
        await get_folder_for_workspace(
            db, workspace=workspace, folder_id=folder_id, for_update=True
        )
    return folder_id


def require_reservation_match(
    reservation: FileUpload,
    *,
    workspace: Workspace,
    object_key: str,
    content_type: str,
    size_bytes: int,
    content_hash: str,
) -> None:
    """Rejects content that differs from an unconsumed workspace reservation."""
    if (
        reservation.workspace_id != workspace.id
        or reservation.scope != "workspace"
        or reservation.consumed_at is not None
        or reservation.object_key != object_key
        or reservation.content_type != content_type
        or reservation.declared_size_bytes != size_bytes
        or reservation.declared_content_hash != content_hash
    ):
        raise ValueError("File content must match its workspace reservation")


def private_ref_from_key(object_key: str):
    """Return a private storage ref for a workspace file object key."""
    return make_storage_object_ref(StorageBucket.PRIVATE, object_key)


async def best_effort_delete_file_object(
    object_key: str | None,
    *,
    provider: StorageProvider | None = None,
    bucket: StorageBucket = StorageBucket.PRIVATE,
) -> None:
    """Delete a private file object without failing the surrounding operation."""
    if not object_key:
        return
    try:
        storage_provider = provider or get_storage_provider()
        await storage_provider.delete_object(make_storage_object_ref(bucket, object_key))
    except Exception:
        logger.warning(
            "Failed to delete private file object",
            extra={"bucket": bucket.value, "object_key": object_key},
            exc_info=True,
        )


def distinct_object_keys(revisions: list[FileRevision]) -> set[str]:
    """Return distinct original and derived object keys for revisions."""
    keys: set[str] = set()
    for revision in revisions:
        keys.add(revision.object_key)
        keys.update(
            key for key in (revision.markdown_object_key, revision.transcript_object_key) if key
        )
    return keys


async def delete_revision_objects(
    revisions: list[FileRevision], *, provider: StorageProvider | None = None
) -> None:
    """Best-effort delete of every stored object and Gemini file the revisions hold."""
    storage_provider = provider or get_storage_provider()
    for object_key in distinct_object_keys(revisions):
        await best_effort_delete_file_object(object_key, provider=storage_provider)
    for revision in revisions:
        if revision.gemini_file_name is not None:
            await delete_gemini_file(revision.gemini_file_name)


async def get_file_folder_name(
    db: AsyncSession,
    *,
    workspace: Workspace,
    file: File,
) -> str | None:
    """Resolve the current live folder name for a file response."""
    if file.folder_id is None:
        return None
    return (
        await get_folder_for_workspace(
            db,
            workspace=workspace,
            folder_id=file.folder_id,
        )
    ).name


def revision_video_metadata(revision: FileRevision | None) -> VideoMetadata | None:
    """Returns a video revision's probe result, or None before the probe stores one."""
    if revision is None or revision.media_metadata is None:
        return None
    return VideoMetadata.model_validate(revision.media_metadata)


def format_duration(duration_ms: int) -> str:
    """Formats a duration as M:SS, or H:MM:SS from one hour."""
    minutes, seconds = divmod(duration_ms // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def describe_video(metadata: VideoMetadata) -> str:
    """Summarises a video as it plays: duration, upright dimensions, frame rate, and audio."""
    parts = [format_duration(metadata.duration_ms)]
    if metadata.width and metadata.height:
        width, height = metadata.width, metadata.height
        # Phones store portrait video as landscape frames with a rotation flag.
        if metadata.rotation in (90, 270):
            width, height = height, width
        parts.append(f"{width}x{height}")
    if metadata.fps:
        parts.append(f"{metadata.fps:g} fps")
    parts.append("with audio" if metadata.has_audio else "no audio")
    return ", ".join(parts)


def file_to_read(
    file: File,
    *,
    folder_name: str | None,
    actor: User | None = None,
    revision: FileRevision | None = None,
) -> FileRead:
    """Serializes a file model for API responses, with video metadata when given its revision."""
    if file.current_revision_id is None:
        raise RuntimeError("Workspace file has no current revision")
    return FileRead(
        id=file.id,
        scope=file.scope,
        is_published=file.is_published,
        published_revision_id=file.published_revision_id,
        can_manage_platform=can_manage_platform_content(
            scope=file.scope,
            deleted=file.deleted,
            actor=actor,
        ),
        workspace_id=file.workspace_id,
        name=file.name,
        description=file.description,
        folder_id=file.folder_id,
        folder_name=folder_name,
        category=file.category,
        content_type=file.content_type,
        extension=file.extension,
        size_bytes=file.size_bytes,
        content_hash=file.content_hash,
        current_revision_id=file.current_revision_id,
        revision_count=file.revision_count,
        processing_status=file.processing_status,
        processing_error=file.processing_error,
        video=revision_video_metadata(revision),
        ai_generated=revision is not None and revision.generation is not None,
        created_at=file.created_at,
        updated_at=file.updated_at,
    )


def revision_to_read(revision: FileRevision) -> FileRevisionRead:
    """Serialize a file revision model for API responses."""
    return FileRevisionRead(
        id=revision.id,
        revision_number=revision.revision_number,
        revision_kind=revision.revision_kind,
        content_type=revision.content_type,
        size_bytes=revision.size_bytes,
        content_hash=revision.content_hash,
        created_by_user_id=revision.created_by_user_id,
        created_by_agent_id=revision.created_by_agent_id,
        created_by_system=revision.created_by_system,
        restored_from_revision_id=revision.restored_from_revision_id,
        created_at=revision.created_at,
    )


def file_storage_bucket(scope: ContentScope | str) -> StorageBucket:
    """Returns the explicit private storage class for a file owner."""
    return (
        StorageBucket.PLATFORM_PRIVATE
        if ContentScope(scope) == ContentScope.PLATFORM
        else StorageBucket.PRIVATE
    )


def file_storage_prefix(scope: ContentScope | str, workspace_id: UUID | None) -> str:
    """Validates ownership before constructing a private file namespace."""
    if ContentScope(scope) == ContentScope.PLATFORM and workspace_id is None:
        return "platform"
    if ContentScope(scope) == ContentScope.WORKSPACE and workspace_id is not None:
        return f"workspaces/{workspace_id}"
    raise AppValidationError("Invalid file storage owner")


async def get_file_for_upload(
    db: AsyncSession,
    *,
    scope: ContentScope,
    workspace_id: UUID | None,
    file_id: UUID,
) -> File:
    """Resolves an upload target within its authorised ownership boundary."""
    stmt = select(File).where(
        File.id == file_id,
        File.scope == scope,
        File.workspace_id == workspace_id,
        File.deleted.is_(False),
    )
    file = await db.scalar(stmt)
    if file is None:
        if scope == ContentScope.WORKSPACE:
            visible = await db.scalar(
                select(File).where(File.id == file_id, visible_file_filter(workspace_id))
            )
            if visible is not None:
                require_workspace_file(visible)
        raise NotFoundError("File not found", resource_type="file", resource_id=str(file_id))
    return file


def require_declared_upload_size(actual_size: int, upload: FileUpload) -> None:
    """Rejects bytes that differ from the persisted upload declaration."""
    if actual_size != upload.declared_size_bytes:
        raise AppValidationError(
            "Uploaded file size does not match the declared size", field="size_bytes"
        )


def apply_file_metadata_update(
    file: File, *, name: str | None, description: str | None, fields_set: set[str]
) -> list[str]:
    """Updates metadata while preserving the file extension."""
    changed_fields: list[str] = []
    if "name" in fields_set and name is not None:
        filename = safe_filename(name)
        if PurePosixPath(filename).suffix.lower() != file.extension:
            raise AppValidationError("File rename must keep the existing extension", field="name")
        if filename != file.name:
            file.name = filename
            changed_fields.append("name")
    if "description" in fields_set and description != file.description:
        file.description = description
        changed_fields.append("description")
    return changed_fields


async def conversation_file_revision_id(
    db: AsyncSession,
    *,
    workspace_id: UUID,
    conversation_id: UUID,
    file_id: UUID,
) -> UUID | None:
    """Returns a conversation's revision pin within its workspace."""
    from models.files import FileReference

    return await db.scalar(
        select(FileReference.file_revision_id).where(
            FileReference.workspace_id == workspace_id,
            FileReference.target_type == "conversation",
            FileReference.target_id == conversation_id,
            FileReference.file_id == file_id,
        )
    )


async def require_file_copy_editor(db: AsyncSession, *, actor: User, workspace: Workspace) -> None:
    membership = await db.scalar(
        select(WorkspaceMembership)
        .join(Workspace, Workspace.id == WorkspaceMembership.workspace_id)
        .join(User, User.id == WorkspaceMembership.user_id)
        .where(
            WorkspaceMembership.workspace_id == workspace.id,
            WorkspaceMembership.user_id == actor.id,
            WorkspaceMembership.deleted.is_(False),
            Workspace.deleted.is_(False),
            Workspace.status == "active",
            User.deleted.is_(False),
            User.is_active.is_(True),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if membership is None:
        raise AuthorizationError("Requires active workspace write access")
    require_file_write_access(membership)


async def get_file_copy_source(
    db: AsyncSession, *, workspace: Workspace, file_id: UUID, revision_id: UUID, lock: bool = False
) -> tuple[File, FileRevision]:
    statement = (
        select(File)
        .where(File.id == file_id, File.scope == "platform", visible_file_filter(workspace.id))
        .execution_options(populate_existing=True)
    )
    if lock:
        statement = statement.with_for_update()
    source = await db.scalar(statement)
    if source is None:
        raise NotFoundError("Published platform file not found")
    revision = await get_visible_file_revision(
        db, workspace_id=workspace.id, file=source, revision_id=revision_id
    )
    return source, revision


def file_name_search_filter(search: str) -> ColumnElement[bool]:
    """Matches file names without treating search characters as LIKE wildcards."""
    return File.name.ilike(contains_pattern(search), escape="\\")


def file_sort_column(
    sort_by: str, sort_direction: str
) -> InstrumentedAttribute[Any] | ColumnElement[Any]:
    """Returns the allowed File sort column after validating its direction."""
    columns = {
        "created_at": File.created_at,
        "extension": File.extension,
        "name": File.name.collate("C"),
        "processing_status": File.processing_status,
        "size_bytes": File.size_bytes,
        "updated_at": File.updated_at,
    }
    column = columns.get(sort_by)
    if column is None:
        raise AppValidationError("Unknown file sort field", field="sort_by")
    if sort_direction not in {"asc", "desc"}:
        raise AppValidationError("Unknown file sort direction", field="sort_direction")
    return column
