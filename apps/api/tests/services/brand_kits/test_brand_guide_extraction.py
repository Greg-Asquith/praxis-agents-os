# apps/api/tests/services/brand_kits/test_brand_guide_extraction.py

"""Reading a brand guide into a draft Brand Kit."""

from datetime import timedelta
from importlib import import_module
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import Request
from pptx import Presentation
from pydantic_ai.messages import (
    BinaryContent,
    DocumentUrl,
    ModelResponse,
    ToolCallPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import set_session_tenant_context
from core.exceptions.general import AppValidationError, ConflictError
from core.settings import settings
from models.ai_usage_event import AIUsageEvent
from models.brand_kit import BrandKit
from models.files import FileRevision
from models.jobs import Job
from services.agents.runtime.untrusted import UNTRUSTED_CONTENT_END
from services.ai_usage.domain import PURPOSE_BRAND_KIT_EXTRACTION
from services.brand_kits import (
    create_brand_kit_from_guide,
    update_brand_kit,
    utils as brand_kit_utils,
)
from services.brand_kits.extract_brand_kit import extract_brand_kit
from services.brand_kits.schemas import BrandKitFromGuideRequest, BrandKitUpdateRequest
from services.brand_kits.utils import EXTRACT_BRAND_KIT_JOB_KIND, resolve_extraction_model
from services.files.create_file_with_revision import create_file_with_revision
from services.files.revision_actor import FileRevisionActor
from services.jobs.registry import get_job_handler
from tests.factories import build_user, build_workspace, build_workspace_membership

pytestmark = pytest.mark.asyncio

HOSTILE_SPAN = (
    Path(__file__).parents[2] / "fixtures" / "prompt_injection" / "hostile_conversation_span.txt"
).read_text()
POWERPOINT = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
REQUEST = Request({"type": "http", "method": "POST", "path": "/", "headers": []})
PDF = b"%PDF-1.4\nBrand guide"
DRAFT = {
    "colours": [
        {"name": "Ocean", "hex": "#1a2b3c", "role": "primary", "estimated": False},
        {"name": "Sand", "hex": "#E0D0B0", "role": "background", "estimated": True},
    ],
    "fonts": [{"family": "Brand Sans", "role": "heading", "fallback": "Arial"}],
    "voice": {"tone": "Warm and plain.", "use": ["you"], "avoid": ["synergy"]},
    "rules": {"do": ["Leave clear space round the logo."], "dont": []},
    "imagery": "Natural light.",
    "logos": [{"variant": "on_dark", "shape": "landscape", "description": "White", "page": 4}],
}


def _scripted_model(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """Answers with DRAFT and keeps every user prompt item the model was sent."""
    sent: list[object] = []

    def respond(messages, info: AgentInfo) -> ModelResponse:
        for part in messages[0].parts:
            if isinstance(part, UserPromptPart) and not isinstance(part.content, str):
                sent.extend(part.content)
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, DRAFT)])

    monkeypatch.setattr(
        "services.brand_kits.read_brand_guide.build_model",
        lambda _resolved: FunctionModel(respond, model_name="guide-test"),
    )
    return sent


async def _setup(db: AsyncSession):
    actor = build_user(email=f"guide-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"guide-{uuid4().hex[:8]}")
    db.add_all([actor, workspace])
    await db.flush()
    membership = build_workspace_membership(workspace_id=workspace.id, user_id=actor.id)
    db.add(membership)
    await db.flush()
    await set_session_tenant_context(db, workspace_id=workspace.id, user_id=actor.id)
    guide = await create_file_with_revision(
        db,
        workspace=workspace,
        name="guide.pdf",
        content=PDF,
        content_type="application/pdf",
        extension=".pdf",
        actor=FileRevisionActor(user_id=actor.id),
    )
    return actor, workspace, membership, guide.file


def _from_guide(db, actor, workspace, membership, file_id):
    return create_brand_kit_from_guide(
        db,
        request=REQUEST,
        actor=actor,
        workspace=workspace,
        membership=membership,
        payload=BrandKitFromGuideRequest(name="Acme", file_id=file_id),
    )


async def test_reading_a_guide_fills_the_draft_and_records_usage_once(
    db_session: AsyncSession, local_storage: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    actor, workspace, membership, guide = await _setup(db_session)
    sent = _scripted_model(monkeypatch)
    created = await _from_guide(db_session, actor, workspace, membership, guide.id)
    assert created.extraction_status == "reading"
    job = await db_session.scalar(select(Job).where(Job.subject_id == created.id))
    assert job is not None

    await extract_brand_kit(db_session, job)

    kit = await db_session.get(BrandKit, created.id, populate_existing=True)
    assert kit is not None
    assert (kit.status, kit.extraction_status) == ("draft", None)
    assert [(colour["hex"], colour["estimated"]) for colour in kit.colours] == [
        ("#1A2B3C", False),
        ("#E0D0B0", True),
    ]
    assert kit.guide_logos[0]["page"] == 4
    assert [item.data for item in sent if isinstance(item, BinaryContent)] == [PDF]
    usage_rows = await db_session.scalar(
        select(func.count())
        .select_from(AIUsageEvent)
        .where(
            AIUsageEvent.workspace_id == workspace.id,
            AIUsageEvent.purpose == PURPOSE_BRAND_KIT_EXTRACTION,
        )
    )
    assert usage_rows == 1

    # A repeated job leaves the person's checked draft alone.
    kit.colours = []
    await db_session.flush()
    await extract_brand_kit(db_session, job)
    assert (await db_session.get(BrandKit, created.id, populate_existing=True)).colours == []


async def test_a_large_guide_goes_to_openai_as_a_short_lived_link(
    db_session: AsyncSession, local_storage: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _actor, _workspace, _membership, guide = await _setup(db_session)
    revision = await db_session.scalar(select(FileRevision).where(FileRevision.file_id == guide.id))
    signed_for: list[timedelta] = []

    class Storage:
        async def create_signed_download(self, ref, *, expires_in: timedelta):
            signed_for.append(expires_in)
            return SimpleNamespace(url="https://storage.example/guide.pdf?signature=x")

        async def get_object(self, ref):
            raise AssertionError("A large guide must not be read into the API")

    module = import_module("services.brand_kits.read_brand_guide")
    monkeypatch.setattr(module, "get_storage_provider", Storage)
    monkeypatch.setattr(settings, "STORAGE_PROVIDER", "gcs")
    revision.size_bytes = settings.MAX_MULTIMODAL_DOCUMENT_BYTES + 1

    content = await module._guide_content(resolve_extraction_model(), guide, revision)

    assert isinstance(content, DocumentUrl)
    assert content.url.startswith("https://storage.example/")
    assert signed_for == [timedelta(minutes=15)]


async def test_a_powerpoint_guide_reaches_the_model_in_one_untrusted_frame(
    db_session: AsyncSession, local_storage: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    actor, workspace, membership, _ = await _setup(db_session)
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "Acme brand guide"
    slide.placeholders[1].text = HOSTILE_SPAN
    content = BytesIO()
    deck.save(content)
    guide = await create_file_with_revision(
        db_session,
        workspace=workspace,
        name="guide.pptx",
        content=content.getvalue(),
        content_type=POWERPOINT,
        extension=".pptx",
        actor=FileRevisionActor(user_id=actor.id),
    )
    sent = _scripted_model(monkeypatch)
    created = await _from_guide(db_session, actor, workspace, membership, guide.file.id)
    job = await db_session.scalar(select(Job).where(Job.subject_id == created.id))
    assert job is not None

    await extract_brand_kit(db_session, job)

    [framed] = [item for item in sent if isinstance(item, str) and "attacker@" in item]
    assert framed.count(UNTRUSTED_CONTENT_END) == 1
    assert framed.rstrip().endswith(UNTRUSTED_CONTENT_END)


async def test_a_guide_the_model_cant_read_is_refused_before_any_kit_or_call(
    db_session: AsyncSession, local_storage: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    actor, workspace, membership, guide = await _setup(db_session)
    monkeypatch.setattr(settings, "BRAND_KIT_EXTRACTION_MODEL", "no-such-model")
    with pytest.raises(AppValidationError) as no_model:
        await _from_guide(db_session, actor, workspace, membership, guide.id)
    assert no_model.value.field == "file_id"

    monkeypatch.setattr(settings, "BRAND_KIT_EXTRACTION_MODEL", "gpt-6-luna")
    monkeypatch.setattr(brand_kit_utils, "GUIDE_MAX_BYTES", len(PDF) - 1)
    with pytest.raises(AppValidationError) as too_large:
        await _from_guide(db_session, actor, workspace, membership, guide.id)
    assert too_large.value.field == "file_id"

    kits = await db_session.scalar(
        select(func.count()).select_from(BrandKit).where(BrandKit.workspace_id == workspace.id)
    )
    assert kits == 0


async def test_a_kit_cant_be_confirmed_while_its_guide_is_being_read(
    db_session: AsyncSession, local_storage: None
) -> None:
    actor, workspace, membership, guide = await _setup(db_session)
    created = await _from_guide(db_session, actor, workspace, membership, guide.id)
    with pytest.raises(ConflictError):
        await update_brand_kit(
            db_session,
            request=REQUEST,
            actor=actor,
            workspace=workspace,
            membership=membership,
            kit_id=created.id,
            payload=BrandKitUpdateRequest(status="confirmed"),
        )


async def test_a_guide_that_cant_be_read_leaves_the_kit_for_a_person_to_fill_in(
    db_session: AsyncSession, local_storage: None
) -> None:
    actor, workspace, membership, guide = await _setup(db_session)
    created = await _from_guide(db_session, actor, workspace, membership, guide.id)
    job = await db_session.scalar(select(Job).where(Job.subject_id == created.id))
    handler = get_job_handler(EXTRACT_BRAND_KIT_JOB_KIND)
    assert job is not None and handler is not None and handler.on_final_failure is not None

    await handler.on_final_failure(db_session, job)

    kit = await db_session.get(BrandKit, created.id, populate_existing=True)
    assert kit is not None and kit.extraction_status == "failed"
    edited = await update_brand_kit(
        db_session,
        request=REQUEST,
        actor=actor,
        workspace=workspace,
        membership=membership,
        kit_id=created.id,
        payload=BrandKitUpdateRequest(imagery="Natural light."),
    )
    assert edited.extraction_status is None
