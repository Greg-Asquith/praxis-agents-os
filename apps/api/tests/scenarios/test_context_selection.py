# apps/api/tests/scenarios/test_context_selection.py

"""An agent selecting an account mid-run, through the real runtime lifecycle."""

from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic_ai import RunContext
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.database import set_session_tenant_context
from models.integration_context import ActiveContextSelection
from models.user import User
from models.workspace import Workspace, WorkspaceRole
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.code_mode import RUN_CODE_TOOL_NAME
from services.agents.runtime.tools.contract import TOOL_EFFECT_WRITE, IntegrationToolBinding
from services.agents.runtime.tools.registry import RUNTIME_TOOL_CATALOG, runtime_tool
from services.integrations.context.domain import (
    LIST_AVAILABLE_CONTEXT_TOOL_NAME,
    SET_ACTIVE_CONTEXT_TOOL_NAME,
)
from services.integrations.manifest import PROVIDER_MANIFESTS, IntegrationProviderManifest
from tests.factories import (
    build_external_credential,
    build_integration_connection,
    build_integration_resource,
)
from tests.support.approvals import ScenarioDecision
from tests.support.delegation import resume_scenario
from tests.support.scenario import (
    ScenarioContext,
    ToolCall,
    ToolTurn,
    build_scenario_agent,
    run_scenario,
    scripted_model,
)

READ_TOOL = "scenario_mail_search"
WRITE_TOOL = "scenario_mail_send"
SWITCH_OFF_TOOL = "scenario_switch_off"
CLEAR_TOOL = "scenario_clear_selection"
BINDING = IntegrationToolBinding(
    provider_keys=frozenset({"test_provider"}), resource_types=frozenset({"test_resource"})
)


@pytest.fixture(autouse=True)
def mail_tools(monkeypatch):
    monkeypatch.setitem(
        PROVIDER_MANIFESTS,
        "test_provider",
        IntegrationProviderManifest(
            provider_key="test_provider",
            display_name="Scenario Mail",
            auth_modes=("api_key",),
            owner_scope="user",
            resource_types=("test_resource",),
            required_form_fields=("api_key",),
        ),
    )

    def account_names(ctx: RunContext[RuntimeDeps]) -> list[str]:
        return [entry.display_name for entry in ctx.deps.active_context.compatible_entries(BINDING)]

    @runtime_tool(
        name=READ_TOOL,
        description="Search mailbox messages.",
        provider="test_provider",
        takes_ctx=True,
        code_eligible=True,
        integration_binding=BINDING,
    )
    async def search(ctx: RunContext[RuntimeDeps]) -> list[str]:
        return account_names(ctx)

    @runtime_tool(
        name=WRITE_TOOL,
        description="Send a mailbox message.",
        provider="test_provider",
        takes_ctx=True,
        effect=TOOL_EFFECT_WRITE,
        integration_binding=BINDING,
    )
    async def send(ctx: RunContext[RuntimeDeps]) -> list[str]:
        return account_names(ctx)

    @runtime_tool(
        name=SWITCH_OFF_TOOL, description="Turn the switch off.", takes_ctx=True, configurable=False
    )
    async def switch_off(ctx: RunContext[RuntimeDeps]) -> str:
        await _set_switch(ctx.deps.db, ctx.deps.workspace.id, enabled=False)
        return "off"

    @runtime_tool(
        name=CLEAR_TOOL, description="Clear the picker.", takes_ctx=True, configurable=False
    )
    async def clear(ctx: RunContext[RuntimeDeps]) -> str:
        await ctx.deps.db.execute(
            delete(ActiveContextSelection).where(
                ActiveContextSelection.conversation_id == ctx.deps.conversation.id
            )
        )
        return "cleared"

    yield
    for name in (READ_TOOL, WRITE_TOOL, SWITCH_OFF_TOOL, CLEAR_TOOL):
        RUNTIME_TOOL_CATALOG.pop(name, None)


@dataclass(frozen=True)
class MailScenario:
    context: ScenarioContext
    mailbox_id: UUID

    @property
    def select_call(self) -> ToolCall:
        target = {"type": "resource", "integration_resource_id": str(self.mailbox_id)}
        return ToolCall(SET_ACTIVE_CONTEXT_TOOL_NAME, {"targets": [target]}, "select")


async def _set_switch(db: AsyncSession, workspace_id: UUID, *, enabled: bool) -> None:
    await db.execute(
        update(Workspace)
        .where(Workspace.id == workspace_id)
        .values(agent_context_selection_enabled=enabled)
        .execution_options(synchronize_session=False)
    )


async def _mail_scenario(
    session_factory: async_sessionmaker[AsyncSession], *, enabled: bool = True, **agent: Any
) -> MailScenario:
    """Connects the person's mailbox without selecting it."""
    context = await build_scenario_agent(session_factory, **agent)
    async with session_factory() as db:
        await set_session_tenant_context(
            db, workspace_id=context.workspace_id, user_id=context.user_id
        )
        await _set_switch(db, context.workspace_id, enabled=enabled)
        user = await db.get(User, context.user_id)
        credential = build_external_credential(principal_fingerprint=uuid4().hex.ljust(64, "0"))
        db.add(credential)
        await db.flush()
        connection = build_integration_connection(
            credential=credential, user=user, owner_user_id=user.id, status="active"
        )
        mailbox = build_integration_resource(
            connection=connection, display_name="me@example.com", enabled=True
        )
        db.add_all([connection, mailbox])
        await db.commit()
    return MailScenario(context=context, mailbox_id=mailbox.id)


@pytest.mark.deferred_tools
async def test_the_agent_selects_a_mailbox_and_reads_it_in_the_same_run(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    scenario = await _mail_scenario(db_session_factory, tool_names=[READ_TOOL])
    search_tools = ToolCall("search_tools", {"queries": ["Scenario Mail message"]})
    script = ToolCall(RUN_CODE_TOOL_NAME, {"code": f"await {READ_TOOL}()"})
    seen: list = []
    model = scripted_model(
        turns=[
            ToolTurn((search_tools,)),
            # Selecting in the same response doesn't unlock the tool until the next step.
            ToolTurn(
                (
                    script,
                    ToolCall(LIST_AVAILABLE_CONTEXT_TOOL_NAME, {}),
                    scenario.select_call,
                    ToolCall(READ_TOOL, {}),
                )
            ),
            ToolTurn((search_tools,)),
            ToolTurn((ToolCall(READ_TOOL, {}), script)),
            "I used me@example.com.",
        ],
        seen_requests=seen,
    )

    result = await run_scenario(db_session_factory, scenario.context, model=model)

    assert result.run.status == "completed"
    revealed = [
        READ_TOOL in info.model_request_parameters.revealed_tool_names for _messages, info in seen
    ]
    assert revealed == [False, False, False, True, True]
    [listed] = result.tool_returns(LIST_AVAILABLE_CONTEXT_TOOL_NAME)
    assert [account["id"] for account in listed["content"]["accounts"]] == [
        str(scenario.mailbox_id)
    ]
    # Only the calls after the selection reached the tool.
    assert [item["content"] for item in result.tool_returns(READ_TOOL)] == [["me@example.com"]]
    successes = [row for row in result.audit_rows if row.tool_name == READ_TOOL]
    assert [row.status for row in successes] == ["success", "success"]
    # The instructions stay fixed, so the prompt cache survives the selection.
    assert len({info.instructions for _messages, info in seen}) == 1


@pytest.mark.parametrize(
    ("enabled", "trigger"), [(False, "interactive"), (True, "scheduled"), (True, "delegated")]
)
async def test_the_tools_dont_mount_outside_a_conversation_with_the_switch_on(
    db_session_factory: async_sessionmaker[AsyncSession], enabled: bool, trigger: str
) -> None:
    scenario = await _mail_scenario(
        db_session_factory, enabled=enabled, tool_names=[READ_TOOL], trigger=trigger
    )
    seen: list = []
    await run_scenario(
        db_session_factory,
        scenario.context,
        model=scripted_model(turns=["Done."], seen_requests=seen),
    )

    [(_messages, info)] = seen
    mounted = {tool.name for tool in info.function_tools}
    assert not mounted & {
        LIST_AVAILABLE_CONTEXT_TOOL_NAME,
        SET_ACTIVE_CONTEXT_TOOL_NAME,
        READ_TOOL,
    }


async def test_turning_the_switch_off_mid_run_refuses_the_selection(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    scenario = await _mail_scenario(db_session_factory, tool_names=[READ_TOOL, SWITCH_OFF_TOOL])
    model = scripted_model(
        turns=[
            ToolTurn((ToolCall(SWITCH_OFF_TOOL, {}),)),
            ToolTurn((scenario.select_call,)),
            "I couldn't select it.",
        ]
    )

    result = await run_scenario(db_session_factory, scenario.context, model=model)

    assert result.tool_returns(SET_ACTIVE_CONTEXT_TOOL_NAME) == []
    assert await _saved_selection(db_session_factory, scenario) == []


async def test_selecting_an_account_the_person_cleared_mid_run_doesnt_use_it_twice(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    scenario = await _mail_scenario(db_session_factory, tool_names=[READ_TOOL, CLEAR_TOOL])
    model = scripted_model(
        turns=[
            ToolTurn((scenario.select_call,)),
            ToolTurn((ToolCall(CLEAR_TOOL, {}),)),
            ToolTurn((replace(scenario.select_call, call_id="select-again"),)),
            ToolTurn((ToolCall(READ_TOOL, {}),)),
            "Done.",
        ]
    )

    result = await run_scenario(db_session_factory, scenario.context, model=model)

    assert [item["content"] for item in result.tool_returns(READ_TOOL)] == [["me@example.com"]]


async def test_a_read_only_members_agent_selects_but_cant_write(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    scenario = await _mail_scenario(
        db_session_factory, tool_names=[WRITE_TOOL], role=WorkspaceRole.READ_ONLY
    )
    model = scripted_model(
        turns=[
            ToolTurn((scenario.select_call,)),
            ToolTurn((ToolCall(WRITE_TOOL, {}),)),
            "I can't send from here.",
        ]
    )

    result = await run_scenario(db_session_factory, scenario.context, model=model)

    assert await _saved_selection(db_session_factory, scenario) == [scenario.mailbox_id]
    assert [row.status for row in result.audit_rows if row.tool_name == WRITE_TOOL] == ["denied"]


async def test_an_approval_after_the_selection_resumes_with_it(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    scenario = await _mail_scenario(
        db_session_factory, tool_names=[WRITE_TOOL], tool_policies={WRITE_TOOL: "approval"}
    )
    model = scripted_model(
        turns=[
            ToolTurn((scenario.select_call,)),
            ToolTurn((ToolCall(WRITE_TOOL, {}, "send"),)),
            "Sent.",
        ]
    )
    suspended = await run_scenario(db_session_factory, scenario.context, model=model)
    assert suspended.run.status == "awaiting_approval"

    completed = await resume_scenario(
        db_session_factory,
        scenario.context,
        model=model,
        decisions=[ScenarioDecision(tool_call_id="send", decision="approved")],
    )

    assert completed.run.status == "completed"
    [sent] = completed.tool_returns(WRITE_TOOL)
    assert sent["content"] == ["me@example.com"]


async def _saved_selection(
    session_factory: async_sessionmaker[AsyncSession], scenario: MailScenario
) -> list[UUID]:
    async with session_factory() as db:
        return list(
            await db.scalars(
                select(ActiveContextSelection.integration_resource_id).where(
                    ActiveContextSelection.conversation_id == scenario.context.conversation_id
                )
            )
        )
