# apps/api/services/brand_kits/utils.py

"""Shared Brand Kit helpers: lookups, validation, logo pinning, and reads."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.auth import AuthorizationError
from core.exceptions.general import AppValidationError, ConflictError, NotFoundError
from core.settings import settings
from models.brand_kit import BrandKit, BrandKitLogo
from models.files import File, FileFolder, FileRevision
from models.jobs import Job
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.agents.models import get_model, resolve_catalog_model
from services.agents.models.domain import (
    PROVIDER_GOOGLE,
    PROVIDER_OPENAI,
    ModelConfigurationError,
    ResolvedModel,
)
from services.assets.utils import normalize_content_type
from services.audit_events import AuditAction, AuditResourceType
from services.audit_events.workspace_events import record_workspace_audit_event
from services.brand_kits.domain import BrandKitChoice, RunBrandMode
from services.brand_kits.schemas import (
    BrandColour,
    BrandFont,
    BrandGuideLogo,
    BrandKitContent,
    BrandKitCreateRequest,
    BrandKitFileRead,
    BrandKitLogoInput,
    BrandKitLogoRead,
    BrandKitRead,
    BrandKitUpdateRequest,
    BrandRules,
    BrandVoice,
    ExtractionStatus,
)
from services.files.create_file_with_revision import (
    FileRevisionWriteResult,
    create_file_with_revision,
)
from services.files.revision_actor import FileRevisionActor
from services.files.set_processing_state_for_revision import set_processing_state_for_revision
from services.files.utils import file_revision_ref
from services.storage.factory import get_storage_provider
from services.workspaces.utils import EDITOR_ROLES
from utils.content import ContentScope

MAX_BRAND_KITS_PER_WORKSPACE = 50
EXTRACT_BRAND_KIT_JOB_KIND = "brand_kits.extract"
LOGO_CONTENT_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})
PDF = "application/pdf"
POWERPOINT = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
GUIDE_CONTENT_TYPES = frozenset({PDF, POWERPOINT})
# Gemini on Vertex reads a PDF up to 50 MB from storage, so it doesn't travel inline.
GUIDE_MAX_BYTES = 50 * 1024 * 1024
_NAME_CONSTRAINT = "uq_brand_kits_workspace_name"
_CONTENT_FIELDS = ("colours", "fonts", "voice", "rules", "imagery")


def require_brand_kit_editor(membership: WorkspaceMembership) -> None:
    if membership.role not in EDITOR_ROLES:
        raise AuthorizationError("Requires workspace editor access to change Brand Kits")


async def get_workspace_brand_kit(
    db: AsyncSession, *, workspace_id: UUID, kit_id: UUID, lock: bool = False
) -> BrandKit:
    statement = select(BrandKit).where(
        BrandKit.id == kit_id,
        BrandKit.scope == ContentScope.WORKSPACE,
        BrandKit.workspace_id == workspace_id,
    )
    if lock:
        statement = statement.with_for_update()
    kit = await db.scalar(statement)
    if kit is None:
        raise NotFoundError(
            "Brand Kit not found", resource_type="brand_kit", resource_id=str(kit_id)
        )
    return kit


async def get_master_brand_kit(db: AsyncSession, *, lock: bool = False) -> BrandKit | None:
    statement = select(BrandKit).where(BrandKit.scope == ContentScope.PLATFORM)
    if lock:
        statement = statement.with_for_update()
    return await db.scalar(statement)


async def reading_brand_kit(db: AsyncSession, job: Job, *, lock: bool = False) -> BrandKit | None:
    """The job's kit while it still waits for its guide to be read."""
    if job.workspace_id is None or job.subject_id is None:
        return None
    statement = select(BrandKit).where(
        BrandKit.id == job.subject_id,
        BrandKit.scope == ContentScope.WORKSPACE,
        BrandKit.workspace_id == job.workspace_id,
        BrandKit.extraction_status == "reading",
    )
    if lock:
        statement = statement.with_for_update()
    return await db.scalar(statement)


async def require_brand_kit_capacity(
    db: AsyncSession, *, workspace_id: UUID, lock: bool = True
) -> None:
    """Locks the workspace, so two requests can't both take its last place."""
    if lock:
        # Key share still makes two of these wait in turn, without blocking other inserts.
        await db.execute(
            select(Workspace.id).where(Workspace.id == workspace_id).with_for_update(key_share=True)
        )
    count = await db.scalar(
        select(func.count()).select_from(BrandKit).where(BrandKit.workspace_id == workspace_id)
    )
    if (count or 0) >= MAX_BRAND_KITS_PER_WORKSPACE:
        raise ConflictError(
            f"A workspace can have at most {MAX_BRAND_KITS_PER_WORKSPACE} Brand Kits",
            conflicting_resource="brand_kit",
        )


async def copy_revision_to_workspace(
    db: AsyncSession,
    *,
    revision: FileRevision,
    name: str,
    workspace: Workspace,
    user_id: UUID,
    folder: FileFolder | None = None,
) -> FileRevisionWriteResult:
    """Copies one File revision's content into the workspace as a new File."""
    content = await get_storage_provider().get_object(file_revision_ref(revision))
    result = await create_file_with_revision(
        db,
        workspace=workspace,
        name=name,
        content=content,
        content_type=revision.content_type,
        extension=revision.extension,
        actor=FileRevisionActor(user_id=user_id),
        resolved_folder=folder,
    )
    await set_processing_state_for_revision(
        db, file=result.file, revision=result.revision, initiated_by_user_id=user_id
    )
    return result


def brand_kit_name_conflict(exc: IntegrityError) -> ConflictError | None:
    diag = getattr(getattr(exc, "orig", None), "diag", None)
    if _NAME_CONSTRAINT in str(exc) or getattr(diag, "constraint_name", None) == _NAME_CONSTRAINT:
        return name_taken_error()
    return None


def name_taken_error() -> ConflictError:
    return ConflictError(
        "This workspace already has a Brand Kit with that name",
        conflicting_resource="brand_kit",
    )


async def add_brand_kit(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    workspace: Workspace,
    payload: BrandKitCreateRequest,
    extraction_status: ExtractionStatus | None = None,
) -> BrandKit:
    """Adds a kit and its logos to the workspace, with the audit record of its creation."""
    await require_brand_kit_capacity(db, workspace_id=workspace.id)
    if payload.source_file_id is not None:
        await require_source_file(
            db,
            file_id=payload.source_file_id,
            scope=ContentScope.WORKSPACE,
            workspace_id=workspace.id,
        )
    kit = BrandKit(
        scope=ContentScope.WORKSPACE,
        workspace_id=workspace.id,
        name=payload.name,
        status=payload.status,
        source_file_id=payload.source_file_id,
        extraction_status=extraction_status,
        created_by_user_id=actor.id,
        updated_by_user_id=actor.id,
        **content_columns(payload),
    )
    # One savepoint, so a refused logo leaves no kit behind.
    try:
        async with db.begin_nested():
            db.add(kit)
            await db.flush([kit])
            await replace_logos(db, kit=kit, logos=payload.logos)
    except IntegrityError as exc:
        conflict = brand_kit_name_conflict(exc)
        if conflict is not None:
            raise conflict from exc
        raise
    await record_workspace_audit_event(
        db,
        request=request,
        workspace_id=workspace.id,
        action=AuditAction.CREATE,
        resource_type=AuditResourceType.BRAND_KIT,
        resource_id=kit.id,
        actor=actor,
        details={"brand_kit_name": kit.name, "status": kit.status},
    )
    await db.refresh(kit)
    return kit


def content_columns(content: BrandKitContent | BrandKitUpdateRequest) -> dict[str, Any]:
    """Column values for the content fields the request sets."""
    values: dict[str, Any] = {}
    for field in _CONTENT_FIELDS:
        value = getattr(content, field)
        if value is None:
            continue
        if field == "imagery":
            values[field] = value or None
        elif isinstance(value, list):
            values[field] = [item.model_dump() for item in value]
        else:
            values[field] = value.model_dump()
    return values


async def apply_brand_kit_update(
    db: AsyncSession, *, kit: BrandKit, actor: User, payload: BrandKitUpdateRequest
) -> list[str]:
    """Applies the fields the request sets and returns the names of those that changed."""
    require_not_reading(kit)
    scope = ContentScope(kit.scope)
    values = content_columns(payload)
    for field in ("name", "status"):
        if getattr(payload, field) is not None:
            values[field] = getattr(payload, field)
    if "source_file_id" in payload.model_fields_set:
        # An unchanged guide isn't checked again, so a kit stays editable as its guide grows.
        if payload.source_file_id not in (None, kit.source_file_id):
            await require_source_file(
                db, file_id=payload.source_file_id, scope=scope, workspace_id=kit.workspace_id
            )
        values["source_file_id"] = payload.source_file_id
    changed = [field for field, value in values.items() if getattr(kit, field) != value]
    for field in changed:
        setattr(kit, field, values[field])
    if payload.logos is not None and await replace_logos(db, kit=kit, logos=payload.logos):
        changed.append("logos")
    if changed:
        kit.updated_by_user_id = actor.id
        # A person editing the draft takes over from a guide Praxis couldn't read.
        kit.extraction_status = None
        kit.extraction_error = None
        await db.flush([kit])
    return changed


def require_not_reading(kit: BrandKit) -> None:
    # The draft is replaced when reading ends, so changes made now would be lost.
    if kit.extraction_status == "reading":
        raise ConflictError(
            "Praxis is still reading this kit's brand guide. Try again when it's done.",
            conflicting_resource="brand_kit",
        )


async def require_source_file(
    db: AsyncSession, *, file_id: UUID, scope: ContentScope, workspace_id: UUID | None
) -> None:
    file = await _owned_file(db, file_id=file_id, scope=scope, workspace_id=workspace_id)
    # A move loads the guide into memory to copy it.
    if (
        file is None
        or normalize_content_type(file.content_type) not in GUIDE_CONTENT_TYPES
        or file.size_bytes > GUIDE_MAX_BYTES
    ):
        raise AppValidationError(
            f"The brand guide must be a PDF or PowerPoint File from this workspace, up to "
            f"{_megabytes(GUIDE_MAX_BYTES)}",
            field="source_file_id",
        )


async def replace_logos(
    db: AsyncSession, *, kit: BrandKit, logos: Sequence[BrandKitLogoInput]
) -> bool:
    """Validates and pins each logo, then replaces the kit's logos; returns whether they changed."""
    scope = ContentScope(kit.scope)
    rows: list[BrandKitLogo] = []
    for position, logo in enumerate(logos):
        file = await _owned_file(
            db, file_id=logo.file_id, scope=scope, workspace_id=kit.workspace_id
        )
        if file is None or file.content_type not in LOGO_CONTENT_TYPES:
            raise AppValidationError(
                "Logos must be PNG, JPEG, or WebP images from this workspace's Files",
                field="logos",
                details={"file_id": str(logo.file_id)},
            )
        rows.append(
            BrandKitLogo(
                kit_id=kit.id,
                scope=kit.scope,
                workspace_id=kit.workspace_id,
                file_id=file.id,
                file_revision_id=await _pinned_revision_id(
                    db, file=file, requested=logo.revision_id
                ),
                variant=logo.variant,
                shape=logo.shape,
                position=position,
            )
        )
    current = (
        await db.scalars(
            select(BrandKitLogo)
            .where(BrandKitLogo.kit_id == kit.id)
            .order_by(BrandKitLogo.position)
        )
    ).all()
    if [_logo_key(row) for row in current] == [_logo_key(row) for row in rows]:
        return False
    # Deleted first and on its own, so new positions don't collide with old ones.
    await db.execute(delete(BrandKitLogo).where(BrandKitLogo.kit_id == kit.id))
    db.add_all(rows)
    await db.flush()
    return True


def _logo_key(logo: BrandKitLogo) -> tuple[object, ...]:
    return (logo.file_id, logo.file_revision_id, logo.variant, logo.shape)


async def brand_kit_reads(
    db: AsyncSession, kits: Sequence[BrandKit], *, can_edit: bool
) -> list[BrandKitRead]:
    if not kits:
        return []
    kit_ids = [kit.id for kit in kits]
    logo_rows = (
        await db.execute(
            select(BrandKitLogo, File)
            .join(File, File.id == BrandKitLogo.file_id)
            .where(BrandKitLogo.kit_id.in_(kit_ids), File.deleted.is_(False))
            .order_by(BrandKitLogo.kit_id, BrandKitLogo.position)
        )
    ).all()
    logos: dict[UUID, list[BrandKitLogoRead]] = {kit_id: [] for kit_id in kit_ids}
    for logo, file in logo_rows:
        logos[logo.kit_id].append(
            BrandKitLogoRead(
                id=logo.id,
                file_id=file.id,
                revision_id=logo.file_revision_id,
                file_name=file.name,
                variant=logo.variant,
                shape=logo.shape,
                is_latest=logo.file_revision_id == _latest_revision_id(file),
            )
        )
    source_ids = {kit.source_file_id for kit in kits if kit.source_file_id is not None}
    sources = {
        file.id: BrandKitFileRead(id=file.id, name=file.name)
        for file in (
            await db.scalars(select(File).where(File.id.in_(source_ids), File.deleted.is_(False)))
        )
    }
    return [
        BrandKitRead(
            id=kit.id,
            scope=ContentScope(kit.scope),
            name=kit.name,
            status=kit.status,
            colours=[BrandColour.model_validate(colour) for colour in kit.colours],
            fonts=[BrandFont.model_validate(font) for font in kit.fonts],
            voice=BrandVoice.model_validate(kit.voice),
            rules=BrandRules.model_validate(kit.rules),
            imagery=kit.imagery or "",
            logos=logos[kit.id],
            guide_logos=[BrandGuideLogo.model_validate(logo) for logo in kit.guide_logos],
            source_file=sources.get(kit.source_file_id) if kit.source_file_id else None,
            extraction_status=kit.extraction_status,
            extraction_error=kit.extraction_error,
            can_edit=can_edit,
            created_at=kit.created_at,
            updated_at=kit.updated_at,
        )
        for kit in kits
    ]


async def _owned_file(
    db: AsyncSession, *, file_id: UUID, scope: ContentScope, workspace_id: UUID | None
) -> File | None:
    owner = File.workspace_id == workspace_id if workspace_id else File.workspace_id.is_(None)
    return await db.scalar(
        select(File).where(File.id == file_id, File.scope == scope, owner, File.deleted.is_(False))
    )


def _latest_revision_id(file: File) -> UUID | None:
    # Tools copy only published revisions of platform Files.
    if file.scope == ContentScope.PLATFORM:
        return file.published_revision_id
    return file.current_revision_id


async def _pinned_revision_id(db: AsyncSession, *, file: File, requested: UUID | None) -> UUID:
    if requested is None:
        latest = _latest_revision_id(file)
        if latest is None:
            raise AppValidationError(
                "This logo isn't ready yet. Try again in a moment.", field="logos"
            )
        return latest
    statement = select(FileRevision.id).where(
        FileRevision.id == requested, FileRevision.file_id == file.id
    )
    if file.scope == ContentScope.PLATFORM:
        statement = statement.where(FileRevision.is_published.is_(True))
    if await db.scalar(statement) is None:
        raise AppValidationError("That logo version doesn't exist", field="logos")
    return requested


def require_readable_guide(revision: FileRevision) -> None:
    """Refuses, with a plain message, a guide that the model can't read, before any call."""
    content_type = normalize_content_type(revision.content_type)
    if content_type not in GUIDE_CONTENT_TYPES:
        raise AppValidationError("Choose a PDF or PowerPoint brand guide.", field="file_id")
    resolved = resolve_extraction_model()
    limit = _guide_max_bytes(resolved, revision) if content_type == PDF else GUIDE_MAX_BYTES
    if revision.size_bytes > limit:
        raise AppValidationError(
            f"This brand guide is {_megabytes(revision.size_bytes)}. The system can read guides up to "
            f"{_megabytes(limit)}. Save a smaller copy, such as one with compressed images, "
            "and try again.",
            field="file_id",
        )


def resolve_extraction_model() -> ResolvedModel:
    provider = settings.BRAND_KIT_EXTRACTION_PROVIDER
    model = settings.BRAND_KIT_EXTRACTION_MODEL
    try:
        resolved = resolve_catalog_model(provider, model)
    except ModelConfigurationError as exc:
        raise _not_set_up() from exc
    if not get_model(provider, model).supports_vision:
        raise _not_set_up()
    return resolved


def _not_set_up() -> AppValidationError:
    return AppValidationError(
        "Reading brand guides isn't set up on this Praxis. Ask your administrator to choose a "
        "model that can read documents, or fill in the kit by hand.",
        field="file_id",
    )


def _guide_max_bytes(resolved: ResolvedModel, revision: FileRevision) -> int:
    # OpenAI and the Gemini API take a 50 MB PDF inline; Vertex Gemini reads one from storage.
    if (
        resolved.provider == PROVIDER_OPENAI
        or (resolved.provider == PROVIDER_GOOGLE and not settings.GOOGLE_VERTEX_AI)
        or guide_storage_uri(resolved, revision) is not None
    ):
        return GUIDE_MAX_BYTES
    return settings.MAX_MULTIMODAL_DOCUMENT_BYTES


def guide_storage_uri(resolved: ResolvedModel, revision: FileRevision) -> str | None:
    """The guide's `gs://` URI when Gemini on Vertex can read it from storage."""
    if not settings.GOOGLE_VERTEX_AI or resolved.provider != PROVIDER_GOOGLE:
        return None
    return get_storage_provider().model_input_uri(file_revision_ref(revision))


def _megabytes(size: int) -> str:
    return f"{size / (1024 * 1024):.0f} MB"


async def list_brand_kit_choices(
    db: AsyncSession, *, workspace_id: UUID
) -> tuple[BrandKitChoice, ...]:
    """Every confirmed kit the workspace can use, the master first, then by name."""
    rows = await db.execute(
        select(BrandKit.id, BrandKit.name, BrandKit.scope)
        .where(
            BrandKit.status == "confirmed",
            or_(
                BrandKit.scope == ContentScope.PLATFORM,
                BrandKit.workspace_id == workspace_id,
            ),
        )
        .order_by((BrandKit.scope == ContentScope.PLATFORM).desc(), func.lower(BrandKit.name))
    )
    return tuple(
        BrandKitChoice(id=row.id, name=row.name, is_master=row.scope == ContentScope.PLATFORM)
        for row in rows
    )


def choose_brand_kit(
    choices: Sequence[BrandKitChoice],
    *,
    kit_id: UUID | None,
    no_brand: bool,
    attended: bool,
) -> tuple[RunBrandMode | None, BrandKitChoice | None]:
    """A chosen kit, else the master where the workspace has none, else its only kit."""
    if no_brand:
        return "none", None
    chosen = next((choice for choice in choices if choice.id == kit_id), None)
    if chosen is not None:
        return "kit", chosen
    own = [choice for choice in choices if not choice.is_master]
    if not own:
        master = next((choice for choice in choices if choice.is_master), None)
        return ("kit", master) if master is not None else (None, None)
    if len(own) == 1:
        return "kit", own[0]
    # A default would quietly put the wrong client's brand on the work.
    return ("ask" if attended else "unattended"), None
