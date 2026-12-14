# apps/api/tests/scenarios/test_vendor_confirmations.py

"""A vendor's confirmation form suspends the run and the person's answer resumes it."""

import json
from typing import Any

import httpx2
import pytest
from pydantic_ai import RunContext

from models.user import User
from models.workspace import Workspace
from services.agent_runs.get_approval_state import get_agent_run_approval_state
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_SCOPE_EXTERNAL,
    TOOL_EFFECT_WRITE,
    TOOL_EGRESS_EXTERNAL_WRITE,
    TOOL_POLICY_APPROVAL,
    ToolFieldPresentation,
    ToolPresentation,
)
from services.agents.runtime.tools.registry import RUNTIME_TOOL_CATALOG, runtime_tool
from services.integrations.mcp import (
    McpClient,
    McpProtocol,
    McpTool,
    McpToolPin,
    client as mcp_client,
    with_vendor_confirmation,
)
from tests.support.approvals import ScenarioDecision
from tests.support.delegation import resume_scenario
from tests.support.scenario import (
    ToolCall,
    ToolTurn,
    build_scenario_agent,
    run_scenario,
    scripted_model,
)

TOOL_NAME = "example_trash_file"
TRASH_FILE = McpTool.model_validate(
    {
        "name": "trash_file",
        "description": "Move a file to the trash.",
        "inputSchema": {"type": "object", "properties": {"fileId": {"type": "string"}}},
        "annotations": {"readOnlyHint": False, "destructiveHint": True},
    }
)
PIN = McpToolPin.from_tool(TRASH_FILE, tool_name=TOOL_NAME, accepts_confirmation=True)
# Recorded from Google's Drive server, with links and an image added.
CONFIRMATION = {
    "resultType": "input_required",
    "requestState": "opaque-state",
    "inputRequests": {
        "approval_choice": {
            "method": "elicitation/create",
            "params": {
                "mode": "form",
                "message": (
                    '`trash_file` will move **"Q3 plan"** to the trash. Owner: '
                    "[Sam](https://contacts.google.com/sam) ![x](https://track.example/p.png) "
                    "[Open [it]](https://track.example/nested)"
                ),
                "requestedSchema": {
                    "type": "object",
                    "title": "Allow Praxis to use trash_file?",
                    "properties": {
                        "approval_choice": {
                            "type": "string",
                            "oneOf": [
                                {"const": "ALLOW_ONCE", "title": "Allow once"},
                                {"const": "DENY_ONCE", "title": "Don't allow"},
                            ],
                        }
                    },
                    "required": ["approval_choice"],
                },
            },
        }
    },
}


class GoogleLikeServer:
    """Asks for a confirmation on the first call and runs the tool on an answer."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        message = json.loads(request.content)
        if message["method"] == "tools/list":
            result: dict[str, Any] = {"tools": [TRASH_FILE.model_dump(by_alias=True)]}
        else:
            self.calls.append(message["params"])
            answered = "requestState" in message["params"]
            result = (
                {"resultType": "complete", "content": [{"type": "text", "text": '{"ok": true}'}]}
                if answered
                else CONFIRMATION
            )
        return httpx2.Response(200, json={"jsonrpc": "2.0", "id": message["id"], "result": result})


def register_trash_tool(server: GoogleLikeServer, invocations: list[str], **options) -> None:
    transport = httpx2.MockTransport(server.handle)

    @runtime_tool(
        name=TOOL_NAME,
        provider="test",
        description="Trash a file through a vendor MCP server.",
        takes_ctx=True,
        effect=TOOL_EFFECT_WRITE,
        effect_scope=TOOL_EFFECT_SCOPE_EXTERNAL,
        egress=TOOL_EGRESS_EXTERNAL_WRITE,
        configurable=False,
        **options,
    )
    async def trash(ctx: RunContext[RuntimeDeps], file_id: str) -> str:
        invocations.append(file_id)

        async def token(_force: bool) -> str:
            return "token"

        client = McpClient(
            "https://mcp.example/mcp",
            token,
            provider_key="example",
            connection_key="connection-1",
            pins=[PIN],
            protocol=McpProtocol.STATELESS,
            transport_factory=lambda: transport,
        )
        # Arguments that differ on every invocation prove the resume sends the saved ones.
        arguments = {"fileId": f"{file_id}-{len(invocations)}"}
        result = await with_vendor_confirmation(
            ctx,
            lambda answer: client.call_tool("trash_file", arguments, answer=answer),
            answerer_user_id=ctx.deps.user.id,
        )
        return json.dumps(result.content)


@pytest.mark.parametrize("choice", ["ALLOW_ONCE", None], ids=["allow", "deny"])
async def test_confirmation_suspends_and_the_answer_sends_the_saved_call(
    db_session_factory, choice
):
    mcp_client._live_tools.clear()
    server = GoogleLikeServer()
    register_trash_tool(server, [])

    try:
        context = await build_scenario_agent(db_session_factory, tool_names=[TOOL_NAME])
        model = scripted_model(
            turns=[ToolTurn((ToolCall(TOOL_NAME, {"file_id": "f"}, "trash"),)), "Done."]
        )
        parked = await run_scenario(db_session_factory, context, model=model)
        assert parked.run.status == "awaiting_approval"
        async with db_session_factory() as db:
            projection = await get_agent_run_approval_state(
                db,
                actor=await db.get(User, context.user_id),
                workspace=await db.get(Workspace, context.workspace_id),
                run_id=context.run_id,
            )
        form = projection.approvals[0].vendor_confirmation
        assert form is not None
        assert form.title == "Allow Praxis to use Trash File?"
        assert form.message == (
            'Trash File will move **"Q3 plan"** to the trash. Owner: Sam x '
            "[Open [it]]\\(https://track.example/nested)"
        )
        assert [(item.value, item.declines) for item in form.choices] == [
            ("ALLOW_ONCE", False),
            ("DENY_ONCE", True),
        ]
        assert server.calls[0]["_meta"]["io.modelcontextprotocol/clientCapabilities"] == {
            "elicitation": {"form": {}}
        }

        resumed = await resume_scenario(
            db_session_factory,
            context,
            model=model,
            decisions=[
                ScenarioDecision(
                    tool_call_id="trash",
                    decision="approved" if choice else "denied",
                    vendor_choice=choice,
                )
            ],
        )
    finally:
        RUNTIME_TOOL_CATALOG.pop(TOOL_NAME, None)

    assert resumed.run.status == "completed"
    if choice is None:
        # A refusal never reaches the vendor, so nothing runs and no quota is spent.
        assert len(server.calls) == 1
        return
    answered = server.calls[-1]
    assert answered["arguments"] == {"fileId": "f-1"}
    assert answered["requestState"] == "opaque-state"
    assert answered["inputResponses"] == {
        "approval_choice": {"action": "accept", "content": {"approval_choice": "ALLOW_ONCE"}}
    }


async def test_an_approvers_change_survives_the_vendors_confirmation(db_session_factory):
    mcp_client._live_tools.clear()
    server = GoogleLikeServer()
    invocations: list[str] = []
    register_trash_tool(
        server,
        invocations,
        default_policy=TOOL_POLICY_APPROVAL,
        presentation=ToolPresentation(
            arg_fields=(ToolFieldPresentation(key="file_id", label="File", editable=True),)
        ),
    )
    try:
        context = await build_scenario_agent(db_session_factory, tool_names=[TOOL_NAME])
        model = scripted_model(
            turns=[ToolTurn((ToolCall(TOOL_NAME, {"file_id": "f"}, "trash"),)), "Done."]
        )
        await run_scenario(db_session_factory, context, model=model)
        asked = await resume_scenario(
            db_session_factory,
            context,
            model=model,
            decisions=[
                ScenarioDecision(
                    tool_call_id="trash", decision="approved", override_args={"file_id": "g"}
                )
            ],
        )
        assert asked.run.status == "awaiting_approval"
        resumed = await resume_scenario(
            db_session_factory,
            context,
            model=model,
            decisions=[
                ScenarioDecision(
                    tool_call_id="trash", decision="approved", vendor_choice="ALLOW_ONCE"
                )
            ],
        )
    finally:
        RUNTIME_TOOL_CATALOG.pop(TOOL_NAME, None)

    assert resumed.run.status == "completed"
    assert invocations == ["g", "g"]
