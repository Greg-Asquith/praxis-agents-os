# apps/api/tests/services/brand_kits/test_brand_kit_tools.py

"""What the agent's Brand Kit tools record on the conversation."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic_ai import ModelRetry
from sqlalchemy.ext.asyncio import AsyncSession

from services.agents.runtime.tools.brand_kits import get_brand_kit, use_brand_kit
from tests.services.brand_kits.test_conversation_brand_kits import _foreign_kit_id, _kit, _setup

pytestmark = pytest.mark.asyncio


async def _tool_context(db: AsyncSession):
    user, workspace, conversation, run = await _setup(db)
    acme, draft = _kit(workspace, "Acme"), _kit(workspace, "Draft", status="draft")
    db.add_all([acme, _kit(workspace, "Beta"), draft])
    await db.flush()
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            db=db, run=run, workspace=workspace, user=user, conversation=conversation
        )
    )
    return ctx, acme, draft


async def test_use_brand_kit_records_only_a_confirmed_kit_of_the_workspace_or_no_brand(
    db_session: AsyncSession,
) -> None:
    ctx, acme, draft = await _tool_context(db_session)
    conversation = ctx.deps.conversation
    assert (await get_brand_kit(ctx))["mode"] == "ask"

    for refused in (draft.id, await _foreign_kit_id(), uuid4()):
        with pytest.raises(ModelRetry):
            await use_brand_kit(ctx, refused)
    assert (conversation.brand_kit_id, conversation.no_brand) == (None, False)

    chosen = await use_brand_kit(ctx, acme.id)
    assert chosen["kit"]["id"] == str(acme.id)
    assert (conversation.brand_kit_id, conversation.no_brand) == (acme.id, False)
    read = await get_brand_kit(ctx)
    assert (read["mode"], read["kit"]["id"]) == ("kit", str(acme.id))

    assert (await use_brand_kit(ctx, None))["kit"] is None
    assert (conversation.brand_kit_id, conversation.no_brand) == (None, True)
    assert (await get_brand_kit(ctx))["mode"] == "none"


async def test_a_delegated_run_cant_choose_the_brand(db_session: AsyncSession) -> None:
    ctx, acme, _draft = await _tool_context(db_session)
    ctx.deps.run.trigger = "delegated"

    with pytest.raises(ModelRetry):
        await use_brand_kit(ctx, acme.id)
    with pytest.raises(ModelRetry):
        await use_brand_kit(ctx, None)

    conversation = ctx.deps.conversation
    assert (conversation.brand_kit_id, conversation.no_brand) == (None, False)
