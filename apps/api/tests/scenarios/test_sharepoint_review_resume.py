# apps/api/tests/scenarios/test_sharepoint_review_resume.py

"""A reviewed SharePoint replacement resumes with the target its review resolved."""

import importlib
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import select

from integrations.sharepoint.references import SharePointDriveItemReference
from integrations.sharepoint.tools.update_file import DEFINITION
from models.agent_run import AgentRun
from models.user import User
from models.workspace import Workspace, WorkspaceMembership
from services.agent_runs.review_approval import review_agent_run_approval
from services.agent_runs.schemas import AgentRunReviewApprovalRequest
from services.agents.runtime.approval_projection import build_approval_graph, project_approval_graph
from services.agents.runtime.approval_state import load_suspended_run_state
from services.agents.runtime.entity_references.domain import FileReference
from services.agents.runtime.tools.code_mode import RUN_CODE_TOOL_NAME, build_run_code_tool
from services.agents.runtime.tools.registry import RUNTIME_TOOL_CATALOG
from services.files.utils import sha256_hex
from services.integrations.context.domain import ResolvedActiveContext
from tests.factories import build_file, build_file_revision
from tests.integrations.sharepoint.support import entry, file_metadata
from tests.support.approvals import ScenarioDecision
from tests.support.delegation import resume_scenario
from tests.support.scenario import (
    ToolCall,
    ToolTurn,
    build_scenario_agent,
    run_scenario,
    scripted_model,
)
from utils.quickxorhash import quickxorhash

DATA = b"replacement document bytes"


async def _source(session_factory, context):
    async with session_factory() as db:
        workspace = await db.get(Workspace, context.workspace_id)
        file = build_file(workspace=workspace, size_bytes=len(DATA), content_hash=sha256_hex(DATA))
        db.add(file)
        await db.flush()
        revision = build_file_revision(file)
        db.add(revision)
        await db.flush()
        file.current_revision_id = revision.id
        file.revision_count = 1
        await db.commit()
        return FileReference(entity_id=file.id, label="Source").model_dump(mode="json")


async def _review(session_factory, context, override_args):
    async with session_factory() as db:
        root = await db.get(AgentRun, context.run_id)
        projection = project_approval_graph(build_approval_graph(root, {root.id: root}))
        await review_agent_run_approval(
            db,
            actor=await db.get(User, context.user_id),
            workspace=await db.get(Workspace, context.workspace_id),
            membership=await db.scalar(
                select(WorkspaceMembership).where(
                    WorkspaceMembership.workspace_id == context.workspace_id,
                    WorkspaceMembership.user_id == context.user_id,
                )
            ),
            run_id=root.id,
            payload=AgentRunReviewApprovalRequest(
                approval_id=projection.approvals[0].approval_id,
                approval_revision=projection.approval_revision,
                override_args=override_args,
            ),
        )


def _provider():
    metadata = file_metadata(
        name="report.pdf", size=len(DATA), file={"mimeType": "application/pdf"}
    )
    hashes = {"quickXorHash": quickxorhash(DATA)}
    provider = AsyncMock()
    provider.get.return_value = metadata
    provider.post.return_value = {"uploadUrl": "https://example.sharepoint.com/upload"}
    provider.upload_fragment.return_value = metadata | {
        "eTag": '"version-2"',
        "file": {"mimeType": "application/pdf", "hashes": hashes},
    }
    return provider


def _storage():
    async def stream(_ref):
        yield DATA

    return SimpleNamespace(
        provider_key="local_fs",
        stat_object=AsyncMock(return_value=SimpleNamespace(size_bytes=len(DATA))),
        stream_object=Mock(side_effect=stream),
    )


@pytest.mark.parametrize("nested", [False, True])
async def test_reviewed_replacement_resumes_with_the_resolved_target(
    db_session_factory, monkeypatch, nested
):
    definition = replace(DEFINITION, availability_check=lambda: True)
    monkeypatch.setitem(RUNTIME_TOOL_CATALOG, definition.name, definition)
    monkeypatch.setattr(
        "services.agents.runtime.loop.build_runtime_tools",
        lambda *_args, **_kwargs: [
            build_run_code_tool(((definition, "approval"),))
            if nested
            else definition.to_pydantic_tool(policy="approval")
        ],
    )
    selected = replace(entry(), write_allowed=True)
    active = AsyncMock(return_value=ResolvedActiveContext(entries=(selected,)))
    for target in (
        "services.agents.runtime.execute.setup.resolve_active_context",
        "services.agents.runtime.entity_references.service.resolve_active_context",
    ):
        monkeypatch.setattr(target, active)
    monkeypatch.setattr(
        "services.audit_events.integration_events.get_async_db_session_factory",
        lambda: db_session_factory,
    )
    provider = _provider()
    for target in (
        "integrations.sharepoint.entity_resolvers.drive_item.drive_client_for_principal",
        "integrations.sharepoint.tools.write_utils.drive_client",
    ):
        monkeypatch.setattr(target, AsyncMock(return_value=provider))
    storage = _storage()
    monkeypatch.setattr(
        importlib.import_module("services.integrations.files.read_file_source"),
        "get_storage_provider",
        lambda: storage,
    )

    context = await build_scenario_agent(db_session_factory, tool_names=[definition.name])
    args = {
        "file": SharePointDriveItemReference(
            drive_id="drive", item_id="file", kind="file"
        ).model_dump(mode="json"),
        "expected_version": '"version-1"',
        "source": await _source(db_session_factory, context),
    }
    code_args = ", ".join(f"{key}={value!r}" for key, value in args.items())
    call = (
        ToolCall(RUN_CODE_TOOL_NAME, {"code": f"await {definition.name}({code_args})"}, "workflow")
        if nested
        else ToolCall(definition.name, args, "write")
    )
    model = scripted_model(turns=[ToolTurn((call,)), "The request finished."])
    suspended = await run_scenario(db_session_factory, context, model=model)
    assert suspended.run.status == "awaiting_approval"

    await _review(db_session_factory, context, args)
    async with db_session_factory() as db:
        state = load_suspended_run_state(await db.get(AgentRun, context.run_id))
    reviewed = state.deferred_tool_requests.metadata[call.call_id]["reviewed_args"]
    assert reviewed["file"]["label"] == "report.pdf"

    completed = await resume_scenario(
        db_session_factory,
        context,
        model=model,
        decisions=[
            ScenarioDecision(
                tool_call_id="workflow:1" if nested else call.call_id, decision="approved"
            )
        ],
    )

    assert completed.run.status == "completed"
    assert "approver_changes" not in str([message.parts for message in completed.messages])
    assert provider.post.await_args.args[0].startswith("/drives/drive/items/file")
    assert provider.post.await_args.kwargs["headers"] == {"If-Match": '"version-1"'}
    provider.upload_fragment.assert_awaited_once()
    assert provider.upload_fragment.await_args.args[1] == DATA
