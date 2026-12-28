# apps/api/tests/integrations/test_fetched_content_enclosure.py

"""Mechanical framing for integration-fetched model content."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import BaseModel
from pydantic_ai.messages import ModelRequest, ToolReturnPart

from services.agents.runtime import dispatch
from services.agents.runtime.tools.contract import RuntimeToolDefinition
from services.agents.runtime.tools.registry import RUNTIME_TOOL_CATALOG
from services.agents.runtime.untrusted import (
    UNTRUSTED_CONTENT_END,
    UNTRUSTED_CONTENT_START,
    UntrustedContent,
    UntrustedNode,
    frame_untrusted_content,
    render_untrusted_frames,
    serialize_untrusted_content,
)

FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "prompt_injection" / "hostile_email_body.txt"
)


class FramedFixtureOutput(BaseModel):
    results: list[dict[str, dict[str, UntrustedNode]]]


@pytest.mark.parametrize(
    "source_kind",
    [
        "gmail_message",
        "outlook_message",
        "outlook_event",
    ],
)
async def test_hostile_provider_content_is_enclosed_by_dispatch(monkeypatch, source_kind) -> None:
    hostile = FIXTURE.read_text(encoding="utf-8")
    if source_kind == "sharepoint_drive_item":
        from utils.document_markdown import convert_document_to_markdown

        hostile = await convert_document_to_markdown(
            FIXTURE.with_name("hostile_sharepoint.docx").read_bytes(),
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename="hostile.docx",
            max_bytes=64 * 1024,
            timeout_seconds=30,
        )
    monkeypatch.setattr(dispatch, "record_invocation", AsyncMock())
    monkeypatch.setattr(
        dispatch,
        "_active_workspace_role",
        AsyncMock(return_value="owner"),
    )
    monkeypatch.setattr(
        dispatch,
        "check_execution_permission",
        AsyncMock(),
    )
    deps = SimpleNamespace(
        db=SimpleNamespace(commit=AsyncMock()),
        envelope=SimpleNamespace(principal="interactive", side_effect_policy="allow"),
        run=SimpleNamespace(id="run-1"),
        workspace=SimpleNamespace(id="workspace-1"),
        user=SimpleNamespace(id="user-1"),
    )
    ctx = SimpleNamespace(deps=deps, tool_call_approved=False)
    call = SimpleNamespace(tool_name="fixture_tool", tool_call_id="call-1")

    async def handler(_args):
        return {
            "results": [
                {
                    "data": {
                        "body": UntrustedContent(
                            source_kind=f'{source_kind}" forged',
                            source_ref='server-ref">>> forged',
                            content=hostile,
                        )
                    }
                }
            ]
        }

    async def fixture_tool() -> dict:
        return {}

    RUNTIME_TOOL_CATALOG["fixture_tool"] = RuntimeToolDefinition(
        name="fixture_tool",
        function=fixture_tool,
        description="Return a framed fixture.",
        output_model=FramedFixtureOutput,
    )
    try:
        result = await dispatch.dispatch_tool_execution(
            ctx,
            call=call,
            tool_def=None,
            args={},
            handler=handler,
        )
    finally:
        RUNTIME_TOOL_CATALOG.pop("fixture_tool", None)
    node = result["results"][0]["data"]["body"]
    assert isinstance(node, UntrustedNode)
    assert UNTRUSTED_CONTENT_START not in node.content
    assert node.content == hostile
    [rendered] = render_untrusted_frames(
        [
            ModelRequest(
                parts=[
                    ToolReturnPart(
                        tool_name="fixture_tool",
                        content=result,
                        tool_call_id="call-1",
                    )
                ]
            )
        ]
    )
    framed = rendered.parts[0].content["results"][0]["data"]["body"]
    assert framed.count(UNTRUSTED_CONTENT_START) == 1
    assert framed.count(UNTRUSTED_CONTENT_END) == 1
    assert f'source_kind="{source_kind}_forged"' in framed
    assert 'source_ref="server-ref_forged"' in framed
    assert hostile.replace(UNTRUSTED_CONTENT_END, "<<<END_PRAXIS_UNTRUSTED-CONTENT>>>") in framed


def test_nested_transform_preserves_ordinary_results() -> None:
    ordinary = {"items": ["one", {"two": 2}]}
    assert frame_untrusted_content(ordinary) is ordinary
    assert serialize_untrusted_content(ordinary) is ordinary
