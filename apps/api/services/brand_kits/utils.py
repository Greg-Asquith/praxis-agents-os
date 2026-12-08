# apps/api/services/brand_kits/utils.py

"""Shared Brand Kit helpers: lookups, validation, logo pinning, and reads."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.auth import AuthorizationError
from core.exceptions.general import AppValidationError, ConflictError, NotFoundError
from models.brand_kit import BrandKit, BrandKitLogo
from models.files import File, FileRevision
from models.user import User
from models.workspace import WorkspaceMembership
from services.brand_kits.schemas import (
    BrandColour,
    BrandFont,
    BrandKitContent,
    BrandKitFileRead,
    BrandKitLogoInput,
    BrandKitLogoRead,
    BrandKitRead,
    BrandKitUpdateRequest,
    BrandRules,
    BrandVoice,
)
from services.workspaces.utils import EDITOR_ROLES
from utils.content import ContentScope

MAX_BRAND_KITS_PER_WORKSPACE = 50
LOGO_CONTENT_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})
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


def content_columns(content: BrandKitContent | BrandKitUpdateRequest) -> dict[str, Any]:
    """Column values for the content fields the request sets."""
    values: dict[str, Any] = {}
    for field in _CONTENT_FIELDS:
        if field not in content.model_fields_set and isinstance(content, BrandKitUpdateRequest):
            continue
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
    scope = ContentScope(kit.scope)
    values = content_columns(payload)
    for field in ("name", "status"):
        if getattr(payload, field) is not None:
            values[field] = getattr(payload, field)
    if "source_file_id" in payload.model_fields_set:
        if payload.source_file_id is not None:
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
        await db.flush([kit])
    return changed


async def require_source_file(
    db: AsyncSession, *, file_id: UUID, scope: ContentScope, workspace_id: UUID | None
) -> None:
    if await _owned_file(db, file_id=file_id, scope=scope, workspace_id=workspace_id) is None:
        raise AppValidationError(
            "The brand guide must be one of this workspace's Files", field="source_file_id"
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
            source_file=sources.get(kit.source_file_id) if kit.source_file_id else None,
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
