# apps/api/tests/scenarios/test_attachment_checkpoints.py

"""Attachments are stored once, and later turns replay them with the instructions they were sent with."""

import os

from pydantic_ai.messages import BinaryContent

from core.database import set_session_tenant_context
from services.agents.runtime.persistence import SENT_INSTRUCTIONS_KEY, load_message_history
from tests.support.scenario import (
    build_scenario_agent,
    run_scenario,
    scripted_model,
)


async def test_instructions_are_saved_beside_an_attachment_and_replayed_with_it(
    committed_db_session_factory,
):
    context = await build_scenario_agent(committed_db_session_factory)
    attachment = BinaryContent(
        os.urandom(10_000), media_type="application/pdf", identifier="report"
    )
    result = await run_scenario(
        committed_db_session_factory,
        context,
        model=scripted_model(turns=["Read it."]),
        prompt=["Read this report.", attachment],
    )

    # Any change to `parts` makes Postgres store the attachment again, which is what timed out.
    prompt_row = result.messages[0]
    assert [part["part_kind"] for part in prompt_row.parts["parts"]] == ["user-prompt"]
    assert prompt_row.metadata_json[SENT_INSTRUCTIONS_KEY]

    async with committed_db_session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        history = await load_message_history(db, conversation_id=context.conversation_id)
    prompt, *instructions = history[0].parts
    assert prompt.content[1].data == attachment.data
    assert [part.part_kind for part in instructions] == ["instruction-baseline"]
