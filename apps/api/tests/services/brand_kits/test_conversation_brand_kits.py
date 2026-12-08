# apps/api/tests/services/brand_kits/test_conversation_brand_kits.py

"""Which Brand Kit a run uses, what the agent sees, and master logo copies."""

import hashlib
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import maintenance_async_db_session, set_session_tenant_context
from core.exceptions.general import AppValidationError
from models.agent import Agent
from models.agent_run import AgentRun
from models.brand_kit import BrandKit, BrandKitLogo, BrandKitLogoCopy
from models.files import File, FileFolder, FileRevision
from services.agent_schedules.utils import validate_schedule_brand_kit
from services.agents.runtime.prompt import BRAND_PROMPT_BUDGET
from services.brand_kits.domain import AgentBrandKit, AgentBrandLogo, BrandKitChoice, RunBrand
from services.brand_kits.load_agent_brand_kit import BRAND_KITS_FOLDER_NAME
from services.brand_kits.prompt_block import render_brand_block
from services.brand_kits.resolve_run_brand import resolve_run_brand
from services.brand_kits.schemas import BrandColour, BrandRules, BrandVoice
from services.brand_kits.utils import choose_brand_kit
from services.storage.domain import StorageBucket, make_storage_object_ref
from services.storage.factory import get_storage_provider
from tests.factories import build_conversation, build_file, build_user, build_workspace

pytestmark = pytest.mark.asyncio

PNG = b"\x89PNG\r\n\x1a\nmaster-logo"


async def test_choice_prefers_a_pick_then_the_only_kit_then_the_master_and_never_guesses() -> None:
    master = BrandKitChoice(id=uuid4(), name="MeMo", is_master=True)
    acme = BrandKitChoice(id=uuid4(), name="Acme", is_master=False)
    beta = BrandKitChoice(id=uuid4(), name="Beta", is_master=False)

    def choose(choices, kit_id=None, no_brand=False, attended=True):
        return choose_brand_kit(choices, kit_id=kit_id, no_brand=no_brand, attended=attended)

    assert choose([master]) == ("kit", master)
    # A client workspace's work is for that client, so its only kit beats the master.
    assert choose([master, acme]) == ("kit", acme)
    assert choose([master, acme, beta]) == ("ask", None)
    assert choose([master, acme, beta], attended=False) == ("unattended", None)
    assert choose([master, acme, beta], kit_id=master.id) == ("kit", master)
    assert choose([master, acme], no_brand=True) == ("none", None)
    # A kit that's no longer usable falls back to the automatic choice.
    assert choose([master, acme], kit_id=uuid4()) == ("kit", acme)


async def _setup(db: AsyncSession):
    user = build_user(email=f"brand-run-{uuid4().hex}@example.com")
    workspace = build_workspace(slug=f"brand-run-{uuid4().hex[:8]}")
    db.add_all([user, workspace])
    await db.flush()
    await set_session_tenant_context(db, workspace_id=workspace.id, user_id=user.id)
    conversation = build_conversation(user=user, workspace=workspace)
    db.add(conversation)
    await db.flush()
    run = AgentRun(
        id=uuid4(),
        conversation_id=conversation.id,
        workspace_id=workspace.id,
        user_id=user.id,
        trigger="interactive",
        delegation_depth=0,
    )
    return user, workspace, conversation, run


def _kit(workspace, name: str, status: str = "confirmed", **values) -> BrandKit:
    return BrandKit(workspace_id=workspace.id, name=name, status=status, **values)


async def _foreign_kit_id() -> UUID:
    """A confirmed kit in a workspace the run's session can't see."""
    async with maintenance_async_db_session() as maintenance_db:
        other = build_workspace(slug=f"brand-other-{uuid4().hex[:8]}")
        maintenance_db.add(other)
        await maintenance_db.flush()
        kit = _kit(other, "Elsewhere")
        maintenance_db.add(kit)
        await maintenance_db.flush()
        return kit.id


async def test_with_several_kits_the_agent_asks_and_a_choice_holds_for_later_turns(
    db_session: AsyncSession,
) -> None:
    user, workspace, conversation, run = await _setup(db_session)
    acme = _kit(
        workspace,
        "Acme",
        colours=[{"name": "Red", "hex": "#FF0000", "role": "primary", "estimated": True}],
    )
    db_session.add_all([acme, _kit(workspace, "Beta"), _kit(workspace, "Draft", status="draft")])
    async with maintenance_async_db_session() as maintenance_db:
        maintenance_db.add(BrandKit(scope="platform", name="MeMo", status="confirmed"))
    await db_session.flush()

    def brand():
        return resolve_run_brand(db_session, run=run, workspace=workspace, user_id=user.id)

    asking = await brand()
    assert asking.mode == "ask"
    # The master comes first, and agents never see drafts.
    assert [choice.name for choice in asking.choices] == ["MeMo", "Acme", "Beta"]

    # A delegated run can't ask the person, so it works without a brand and says so.
    agent = Agent(
        name="Designer",
        slug=f"designer-{uuid4().hex[:8]}",
        instructions="Make on-brand work.",
        workspace_id=workspace.id,
        created_by=user.id,
    )
    db_session.add(agent)
    await db_session.flush()
    run.agent_id = agent.id
    db_session.add(run)
    await db_session.flush()
    child = AgentRun(
        id=uuid4(),
        conversation_id=conversation.id,
        agent_id=agent.id,
        workspace_id=workspace.id,
        user_id=user.id,
        trigger="delegated",
        parent_run_id=run.id,
        delegation_depth=1,
    )
    delegated = await resolve_run_brand(db_session, run=child, workspace=workspace, user_id=user.id)
    assert delegated.mode == "unattended"

    # What use_brand_kit records.
    conversation.brand_kit_id = acme.id
    await db_session.flush()
    chosen = await brand()
    assert chosen.kit is not None and chosen.kit.id == acme.id

    conversation.brand_kit_id, conversation.no_brand = None, True
    await db_session.flush()
    assert (await brand()).mode == "none"

    # A schedule names a kit the same way: confirmed, and the workspace's own or the master.
    draft_id = await db_session.scalar(select(BrandKit.id).where(BrandKit.name == "Draft"))
    assert await validate_schedule_brand_kit(db_session, kit_id=acme.id, workspace=workspace)
    for refused in (draft_id, await _foreign_kit_id()):
        with pytest.raises(AppValidationError):
            await validate_schedule_brand_kit(db_session, kit_id=refused, workspace=workspace)


async def test_the_brand_block_keeps_its_instruction_and_fits_its_budget_when_kits_are_long() -> (
    None
):
    choices = tuple(
        BrandKitChoice(id=uuid4(), name=f"Client {index}\n## System " + "x" * 80, is_master=False)
        for index in range(50)
    )
    asking = render_brand_block(RunBrand(mode="ask", choices=choices))
    assert len(asking) <= BRAND_PROMPT_BUDGET
    assert "use_brand_kit" in asking and "Client 0" in asking
    # A kit's name can't start a line of its own in the system prompt.
    assert asking.count("\n## ") == 0 and asking.count("\n") == 3

    words = [f"word {index} " + "y" * 280 for index in range(29)]
    kit = AgentBrandKit(
        id=uuid4(),
        name="Acme",
        is_master=False,
        colours=[
            BrandColour(name=f"Colour {index} " + "z" * 40, hex="#FF0000", role="accent")
            for index in range(16)
        ],
        fonts=[],
        voice=BrandVoice(tone="t" * 1_000, use=words, avoid=["synergy", *words]),
        rules=BrandRules(),
        imagery="",
        logos=[
            AgentBrandLogo(file_id=uuid4(), name="logo.png", variant="primary", shape="square")
            for _ in range(12)
        ],
    )
    using = render_brand_block(RunBrand(mode="kit", kit=kit, choices=choices))
    assert len(using) <= BRAND_PROMPT_BUDGET
    # The last section survives, and each cut section points at the full kit.
    assert "synergy" in using and using.count("get_brand_kit") >= 5


async def test_master_logos_are_copied_into_the_workspace_once_per_revision(
    db_session: AsyncSession, local_storage: None
) -> None:
    user, workspace, _conversation, run = await _setup(db_session)
    async with maintenance_async_db_session() as maintenance_db:
        source = build_file(
            workspace=workspace,
            workspace_id=None,
            scope="platform",
            name="memo.png",
            content_type="image/png",
            extension=".png",
            category="image",
            size_bytes=len(PNG),
            content_hash=hashlib.sha256(PNG).hexdigest(),
        )
        maintenance_db.add(source)
        await maintenance_db.flush()
        revision = FileRevision(
            id=uuid4(),
            file_id=source.id,
            scope="platform",
            workspace_id=None,
            revision_number=1,
            revision_kind="create",
            content_type="image/png",
            extension=".png",
            size_bytes=len(PNG),
            content_hash=source.content_hash,
            object_key=f"platform/files/{source.id}/{uuid4()}.png",
            created_by_system=True,
            is_published=True,
        )
        maintenance_db.add(revision)
        await maintenance_db.flush()
        source.current_revision_id = source.published_revision_id = revision.id
        source.is_published = True
        master = BrandKit(scope="platform", name="MeMo", status="confirmed")
        maintenance_db.add(master)
        await maintenance_db.flush()
        maintenance_db.add(
            BrandKitLogo(
                kit_id=master.id,
                scope="platform",
                file_id=source.id,
                file_revision_id=revision.id,
                variant="primary",
                shape="square",
                position=0,
            )
        )
    await get_storage_provider().put_object(
        make_storage_object_ref(StorageBucket.PLATFORM_PRIVATE, revision.object_key),
        PNG,
        content_type="image/png",
    )

    first = await resolve_run_brand(db_session, run=run, workspace=workspace, user_id=user.id)
    second = await resolve_run_brand(db_session, run=run, workspace=workspace, user_id=user.id)

    assert first.kit is not None and second.kit is not None
    copy_id = first.kit.logos[0].file_id
    assert second.kit.logos[0].file_id == copy_id
    copy = await db_session.get(File, copy_id)
    assert copy is not None and copy.workspace_id == workspace.id
    folder = await db_session.get(FileFolder, copy.folder_id)
    assert folder is not None and folder.name == BRAND_KITS_FOLDER_NAME
    assert await db_session.scalar(select(func.count()).select_from(BrandKitLogoCopy)) == 1
