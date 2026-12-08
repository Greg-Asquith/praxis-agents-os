# apps/api/tests/services/brand_kits/test_brand_kits.py

"""Brand Kit logo rules and moving a kit between workspaces."""

from uuid import uuid4

import pytest
from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import set_session_tenant_context
from core.exceptions.auth import AuthorizationError
from core.exceptions.general import AppValidationError
from models.brand_kit import BrandKit
from models.files import File, FileRevision
from models.workspace import Workspace, WorkspaceRole
from services.brand_kits import (
    create_brand_kit,
    create_brand_kit_from_guide,
    delete_brand_kit,
    move_brand_kit,
    update_brand_kit,
)
from services.brand_kits.schemas import (
    BrandKitCreateRequest,
    BrandKitFromGuideRequest,
    BrandKitLogoInput,
    BrandKitMoveRequest,
    BrandKitUpdateRequest,
)
from services.files.append_file_revision import append_file_revision
from services.files.create_file_with_revision import create_file_with_revision
from services.files.revision_actor import FileRevisionActor
from services.files.utils import file_revision_ref
from services.storage.factory import get_storage_provider
from tests.factories import (
    build_conversation,
    build_user,
    build_workspace,
    build_workspace_membership,
)

pytestmark = pytest.mark.asyncio

REQUEST = Request({"type": "http", "method": "POST", "path": "/", "headers": []})
PNG = b"\x89PNG\r\n\x1a\nlogo"


async def _workspace(db: AsyncSession, actor, role: WorkspaceRole = WorkspaceRole.OWNER):
    workspace = build_workspace(slug=f"brand-{uuid4().hex[:8]}")
    db.add(workspace)
    await db.flush()
    membership = build_workspace_membership(workspace_id=workspace.id, user_id=actor.id, role=role)
    db.add(membership)
    await db.flush()
    return workspace, membership


async def _setup(db: AsyncSession):
    actor = build_user(email=f"brand-{uuid4().hex}@example.com")
    db.add(actor)
    await db.flush()
    workspace, membership = await _workspace(db, actor)
    await set_session_tenant_context(db, workspace_id=workspace.id, user_id=actor.id)
    return actor, workspace, membership


async def _image(db: AsyncSession, workspace: Workspace, actor, content: bytes = PNG) -> File:
    result = await create_file_with_revision(
        db,
        workspace=workspace,
        name="logo.png",
        content=content,
        content_type="image/png",
        extension=".png",
        actor=FileRevisionActor(user_id=actor.id),
    )
    return result.file


def _logo(file: File, **overrides) -> BrandKitLogoInput:
    return BrandKitLogoInput(file_id=file.id, variant="primary", shape="square", **overrides)


async def test_logos_must_be_own_images_and_a_guide_a_pdf_or_powerpoint(
    db_session: AsyncSession, local_storage: None
) -> None:
    actor, workspace, membership = await _setup(db_session)
    other, _ = await _workspace(db_session, actor)
    foreign_image = await _image(db_session, other, actor)
    guide = await create_file_with_revision(
        db_session,
        workspace=workspace,
        name="guide.md",
        content=b"# Brand",
        content_type="text/markdown",
        extension=".md",
        actor=FileRevisionActor(user_id=actor.id),
    )

    def create(**content):
        return create_brand_kit(
            db_session,
            request=REQUEST,
            actor=actor,
            workspace=workspace,
            membership=membership,
            payload=BrandKitCreateRequest(name="Acme", **content),
        )

    for logo_file in (foreign_image, guide.file):
        with pytest.raises(AppValidationError) as refused:
            await create(logos=[_logo(logo_file)])
        assert refused.value.field == "logos"
    # A move copies the guide, so it can't be any File of any size.
    with pytest.raises(AppValidationError) as refused:
        await create(source_file_id=guide.file.id)
    assert refused.value.field == "source_file_id"


async def test_a_read_only_member_cant_change_brand_kits(db_session: AsyncSession) -> None:
    actor, workspace, membership = await _setup(db_session)
    acting = {"request": REQUEST, "actor": actor, "workspace": workspace, "membership": membership}
    kit = await create_brand_kit(db_session, payload=BrandKitCreateRequest(name="Acme"), **acting)
    membership.role = WorkspaceRole.READ_ONLY.value

    attempts = [
        create_brand_kit(db_session, payload=BrandKitCreateRequest(name="Beta"), **acting),
        create_brand_kit_from_guide(
            db_session, payload=BrandKitFromGuideRequest(name="Beta", file_id=uuid4()), **acting
        ),
        update_brand_kit(
            db_session, kit_id=kit.id, payload=BrandKitUpdateRequest(name="Beta"), **acting
        ),
        delete_brand_kit(db_session, kit_id=kit.id, **acting),
    ]
    for attempt in attempts:
        with pytest.raises(AuthorizationError):
            await attempt
    stored = await db_session.get(BrandKit, kit.id, populate_existing=True)
    assert stored is not None and stored.name == "Acme"


async def test_a_logo_stays_on_its_pinned_revision_until_the_kit_is_updated(
    db_session: AsyncSession, local_storage: None
) -> None:
    actor, workspace, membership = await _setup(db_session)
    image = await _image(db_session, workspace, actor)
    pinned = image.current_revision_id
    kit = await create_brand_kit(
        db_session,
        request=REQUEST,
        actor=actor,
        workspace=workspace,
        membership=membership,
        payload=BrandKitCreateRequest(name="Acme", logos=[_logo(image)]),
    )
    await append_file_revision(
        db_session,
        workspace=workspace,
        file_id=image.id,
        content=PNG + b"-v2",
        actor=FileRevisionActor(user_id=actor.id),
    )

    def update(logo: BrandKitLogoInput):
        return update_brand_kit(
            db_session,
            request=REQUEST,
            actor=actor,
            workspace=workspace,
            membership=membership,
            kit_id=kit.id,
            payload=BrandKitUpdateRequest(logos=[logo]),
        )

    kept = await update(_logo(image, revision_id=pinned))
    assert (kept.logos[0].revision_id, kept.logos[0].is_latest) == (pinned, False)
    latest = await update(_logo(image))
    assert latest.logos[0].revision_id != pinned
    assert latest.logos[0].is_latest is True


async def test_moving_needs_a_manager_in_both_workspaces_and_copies_the_files(
    db_session: AsyncSession, local_storage: None
) -> None:
    actor, source, membership = await _setup(db_session)
    target, target_membership = await _workspace(db_session, actor, WorkspaceRole.MEMBER)
    image = await _image(db_session, source, actor)
    kit = await create_brand_kit(
        db_session,
        request=REQUEST,
        actor=actor,
        workspace=source,
        membership=membership,
        payload=BrandKitCreateRequest(name="Acme", status="confirmed", logos=[_logo(image)]),
    )
    conversation = build_conversation(user=actor, workspace=source, brand_kit_id=kit.id)
    db_session.add(conversation)
    await db_session.flush()

    def move():
        return move_brand_kit(
            db_session,
            request=REQUEST,
            actor=actor,
            workspace=source,
            kit_id=kit.id,
            payload=BrandKitMoveRequest(workspace_id=target.id),
        )

    with pytest.raises(AuthorizationError):
        await move()
    target_membership.role = WorkspaceRole.ADMIN.value
    await db_session.flush()
    moved = await move()

    await set_session_tenant_context(db_session, workspace_id=target.id, user_id=actor.id)
    stored = await db_session.get(BrandKit, kit.id, populate_existing=True)
    copy = await db_session.get(File, moved.logos[0].file_id)
    assert stored is not None and stored.workspace_id == target.id
    assert copy is not None and copy.workspace_id == target.id and copy.id != image.id
    revision = await db_session.get(FileRevision, copy.current_revision_id)
    assert revision is not None
    assert await get_storage_provider().get_object(file_revision_ref(revision)) == PNG
    await set_session_tenant_context(db_session, workspace_id=source.id, user_id=actor.id)
    original = await db_session.get(File, image.id, populate_existing=True)
    assert original is not None and not original.deleted
    await db_session.refresh(conversation)
    assert conversation.brand_kit_id is None
