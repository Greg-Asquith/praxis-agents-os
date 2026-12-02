# apps/api/tests/scenarios/test_approval_continuation.py

"""Durable approval acceptance and worker handoff through the public service."""

import asyncio
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from importlib import import_module
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import select

from core.exceptions.general import ConflictError
from models.agent_run import AgentRun
from models.audit_event import AuditEvent
from models.user import User
from models.workspace import Workspace
from services.agent_runs.claim_approval_continuation import claim_approval_continuation
from services.agent_runs.continuation_state import CONTINUATION_KEY, load_approval_continuation
from services.agent_runs.get_approval_state import get_agent_run_approval_state
from services.agent_runs.resume_run_stream import resume_agent_run_stream
from services.agent_runs.schemas import AgentRunResumeDecision, AgentRunResumeRequest
from services.agents.runtime.code_mode.executor import close_code_mode_executor
from services.agents.runtime.run_manager import run_task_registry
from services.agents.runtime.sinks import CollectingSink
from services.agents.runtime.tools.code_mode import RUN_CODE_TOOL_NAME
from services.agents.runtime.tools.registry import RUNTIME_TOOL_CATALOG, runtime_tool
from services.agents.runtime.worker import run_resume_worker
from tests.support.approvals import ScenarioDecision
from tests.support.delegation import resume_scenario, scenario_effects
from tests.support.scenario import (
    ToolCall,
    ToolTurn,
    add_scenario_delegate,
    build_scenario_agent,
    run_scenario,
    scripted_model,
)


@pytest.mark.parametrize("handoff_failure", [False, True])
async def test_accepted_decisions_survive_handoff_and_execute_once(
    committed_db_session_factory, monkeypatch, handoff_failure
):
    factory = committed_db_session_factory
    with scenario_effects() as effects:
        context = await build_scenario_agent(
            factory,
            tool_names=[effects.name],
            trigger="scheduled",
            metadata={"envelope": {"side_effect_policy": "require_approval"}},
        )
        model = scripted_model(
            turns=[
                ToolTurn((ToolCall(effects.name, {"value": "approved once"}, "write"),)),
                "Finished.",
            ]
        )
        monkeypatch.setattr("services.agents.runtime.loop.build_model", lambda _resolved: model)
        parked = await run_scenario(factory, context, model=model)
        assert parked.run.status == "awaiting_approval"
        queued = []

        def capture(_run_id, coroutine, **_kwargs):
            queued.append(coroutine)
            if handoff_failure:
                coroutine.close()
                raise RuntimeError("Response delivery failed")

        monkeypatch.setattr(run_task_registry, "spawn", capture)
        async with factory() as db:
            actor = await db.get(User, context.user_id)
            workspace = await db.get(Workspace, context.workspace_id)
            projection = await get_agent_run_approval_state(
                db, actor=actor, workspace=workspace, run_id=context.run_id
            )
            payload = AgentRunResumeRequest(
                approval_revision=projection.approval_revision,
                decisions=[
                    AgentRunResumeDecision(
                        tool_call_id="write",
                        approval_id=projection.approvals[0].approval_id,
                        decision="approved",
                    )
                ],
            )
        barrier = asyncio.Barrier(2)

        async def submit(value=payload):
            async with factory() as db:
                return await resume_agent_run_stream(
                    db, actor=actor, workspace=workspace, run_id=context.run_id, payload=value
                )

        async def simultaneous():
            await barrier.wait()
            return await submit()

        try:
            attempts = await asyncio.gather(simultaneous(), simultaneous(), return_exceptions=True)
            assert len(queued) == 1
            conflicts = [item for item in attempts if isinstance(item, ConflictError)]
            assert len(conflicts) == 1
            assert conflicts[0].details["code"] == "approval_already_reserved"
            changed = payload.model_copy(
                update={
                    "decisions": [payload.decisions[0].model_copy(update={"decision": "denied"})]
                }
            )
            with pytest.raises(ConflictError) as error:
                await submit(changed)
            assert error.value.details["code"] == "approval_decisions_conflict"
            assert error.value.details["decisions_accepted"] is False
            async with factory() as db:
                root = await db.get(AgentRun, context.run_id)
                reservation = load_approval_continuation(root)
                assert root.status == "running"
                assert reservation.phase == "reserved"
                assert reservation.deferred_tool_results["approvals"]["write"]
                accepted = list(
                    await db.scalars(
                        select(AuditEvent).where(
                            AuditEvent.resource_id == str(root.id),
                            AuditEvent.details["operation"].astext == "approval_accepted",
                        )
                    )
                )
                assert len(accepted) == 1
            assert effects.calls == []
            if handoff_failure:
                async with factory() as db:
                    root = await db.get(AgentRun, context.run_id)
                    root.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
                    await db.commit()
                from services.agent_runs.reap_abandoned import reap_abandoned_runs

                async with factory() as db:
                    await reap_abandoned_runs(db, conversation_id=context.conversation_id)
                    await db.commit()
                    root = await db.get(AgentRun, context.run_id)
                    assert root.outcome == "blocked"
                    assert root.error_code == "agent_run_resume_requires_recovery"
                    assert CONTINUATION_KEY not in (root.metadata_json or {})
                    assert root.completion_json["recovery"]["actions"]
                assert effects.calls == []
            else:
                await queued[0]
                async with factory() as db:
                    root = await db.get(AgentRun, context.run_id)
                    assert root.status == "completed"
                    assert CONTINUATION_KEY not in (root.metadata_json or {})
                assert effects.calls == [(context.run_id, "approved once")]
        finally:
            for coroutine in queued:
                coroutine.close()


async def test_failures_after_confirmed_approval_are_not_presented_as_uncertain(
    committed_db_session_factory, monkeypatch
):
    """A confirmed approved effect must not turn a later ordinary failure into recovery."""
    factory = committed_db_session_factory
    read_name = f"scenario_read_{uuid4().hex}"

    @runtime_tool(
        name=read_name,
        provider="test",
        description="Fail a read after the approved effect completed.",
        configurable=False,
    )
    async def read(field: str) -> str:
        raise RuntimeError("unexpected read failure")

    try:
        with scenario_effects() as effects:
            context = await build_scenario_agent(
                factory,
                tool_names=[effects.name, read_name],
                trigger="scheduled",
                metadata={"envelope": {"side_effect_policy": "require_approval"}},
            )
            model = scripted_model(
                turns=[
                    ToolTurn((ToolCall(effects.name, {"value": "approved once"}, "write"),)),
                    ToolTurn((ToolCall(read_name, {"field": "missing"}, "read"),)),
                    "Finished.",
                ],
            )
            monkeypatch.setattr("services.agents.runtime.loop.build_model", lambda _r: model)
            parked = await run_scenario(factory, context, model=model)
            assert parked.run.status == "awaiting_approval"
            queued = []
            monkeypatch.setattr(
                run_task_registry, "spawn", lambda _id, coroutine, **_kw: queued.append(coroutine)
            )
            async with factory() as db:
                actor = await db.get(User, context.user_id)
                workspace = await db.get(Workspace, context.workspace_id)
                projection = await get_agent_run_approval_state(
                    db, actor=actor, workspace=workspace, run_id=context.run_id
                )
                await resume_agent_run_stream(
                    db,
                    actor=actor,
                    workspace=workspace,
                    run_id=context.run_id,
                    payload=AgentRunResumeRequest(
                        approval_revision=projection.approval_revision,
                        decisions=[
                            AgentRunResumeDecision(
                                tool_call_id="write",
                                approval_id=projection.approvals[0].approval_id,
                                decision="approved",
                            )
                        ],
                    ),
                )
            await queued[0]
            assert effects.calls == [(context.run_id, "approved once")]
            async with factory() as db:
                root = await db.get(AgentRun, context.run_id)
                assert CONTINUATION_KEY not in (root.metadata_json or {})
                read_audits = list(
                    await db.scalars(
                        select(AuditEvent).where(
                            AuditEvent.workspace_id == context.workspace_id,
                            AuditEvent.tool_name == read_name,
                        )
                    )
                )
                assert [row.details["outcome"] for row in read_audits] == ["failed"]
                assert root.status == "failed"
                assert root.error_code == "agent_run_failed"
                assert root.outcome == "error"
                assert root.completion_json["error_code"] == "agent_run_failed"
                actions = root.completion_json["recovery"]["actions"]
                assert {(action["tool_call_id"], action["status"]) for action in actions} >= {
                    ("write", "completed")
                }
                assert not any(action["status"] == "uncertain" for action in actions)
    finally:
        RUNTIME_TOOL_CATALOG.pop(read_name, None)


@pytest.mark.parametrize("worker_fault", ["claimed_elsewhere", "raised"])
async def test_continuation_claim_is_consumed_before_execution(
    committed_db_session_factory, monkeypatch, worker_fault
):
    factory = committed_db_session_factory
    with scenario_effects() as effects:
        context = await build_scenario_agent(
            factory,
            tool_names=[effects.name],
            trigger="scheduled",
            metadata={"envelope": {"side_effect_policy": "require_approval"}},
        )
        await run_scenario(
            factory,
            context,
            model=scripted_model(
                turns=[
                    ToolTurn((ToolCall(effects.name, {"value": "reserved"}, "write"),)),
                ]
            ),
        )
        monkeypatch.setattr(
            run_task_registry, "spawn", lambda _id, coroutine, **_kw: coroutine.close()
        )
        async with factory() as db:
            actor = await db.get(User, context.user_id)
            workspace = await db.get(Workspace, context.workspace_id)
            projection = await get_agent_run_approval_state(
                db, actor=actor, workspace=workspace, run_id=context.run_id
            )
            await resume_agent_run_stream(
                db,
                actor=actor,
                workspace=workspace,
                run_id=context.run_id,
                payload=AgentRunResumeRequest(
                    approval_revision=projection.approval_revision,
                    decisions=[
                        AgentRunResumeDecision(
                            tool_call_id="write",
                            approval_id=projection.approvals[0].approval_id,
                            decision="approved",
                        )
                    ],
                ),
            )
            run = await db.get(AgentRun, context.run_id)
            owner = run.owner_instance_id
        if worker_fault == "claimed_elsewhere":
            async with factory() as db:
                assert (
                    await claim_approval_continuation(
                        db, run_id=context.run_id, owner_instance_id=owner
                    )
                    is not None
                )
        else:
            worker_module = import_module("services.agents.runtime.worker")
            monkeypatch.setattr(
                worker_module, "execute_run", Mock(side_effect=RuntimeError("worker crashed"))
            )
        sink = CollectingSink(run_id=context.run_id, conversation_id=context.conversation_id)
        await run_resume_worker(
            run_id=context.run_id,
            conversation_id=context.conversation_id,
            workspace_id=context.workspace_id,
            user_id=context.user_id,
            sink=sink,
            owner_instance_id=owner,
            expected_status="running",
        )
        assert [event.event for event in sink.events] == ["run.status", "error", "done"]
        assert sink.events[1].data["code"] == (
            "agent_run_resume_already_handled"
            if worker_fault == "claimed_elsewhere"
            else "agent_run_resume_failed"
        )
        async with factory() as db:
            run = await db.get(AgentRun, context.run_id)
            assert run.status == "running"
        assert effects.calls == []


async def test_resume_while_previous_task_finishes_leaves_run_resumable(
    committed_db_session_factory, monkeypatch
):
    factory = committed_db_session_factory
    with scenario_effects() as effects:
        context = await build_scenario_agent(
            factory,
            tool_names=[effects.name],
            trigger="scheduled",
            metadata={"envelope": {"side_effect_policy": "require_approval"}},
        )
        await run_scenario(
            factory,
            context,
            model=scripted_model(
                turns=[ToolTurn((ToolCall(effects.name, {"value": "later"}, "write"),))]
            ),
        )
        monkeypatch.setattr(run_task_registry, "is_running", lambda run_id: True)
        async with factory() as db:
            actor = await db.get(User, context.user_id)
            workspace = await db.get(Workspace, context.workspace_id)
            deadline = (await db.get(AgentRun, context.run_id)).approval_expires_at
            projection = await get_agent_run_approval_state(
                db, actor=actor, workspace=workspace, run_id=context.run_id
            )
            with pytest.raises(ConflictError) as error:
                await resume_agent_run_stream(
                    db,
                    actor=actor,
                    workspace=workspace,
                    run_id=context.run_id,
                    payload=AgentRunResumeRequest(
                        approval_revision=projection.approval_revision,
                        decisions=[
                            AgentRunResumeDecision(
                                tool_call_id="write",
                                approval_id=projection.approvals[0].approval_id,
                                decision="approved",
                            )
                        ],
                    ),
                )
            assert error.value.details["code"] == "agent_run_still_finishing"
        async with factory() as db:
            run = await db.get(AgentRun, context.run_id)
            assert run.status == "awaiting_approval"
            assert run.approval_expires_at == deadline
            assert CONTINUATION_KEY not in (run.metadata_json or {})
        assert effects.calls == []


@pytest.mark.parametrize("child_status", ["cancelled", "missing"])
async def test_unavailable_child_stops_public_resume_without_replacement(
    committed_db_session_factory, monkeypatch, child_status
):
    from services.agents.runtime.entity_references.domain import AgentReference

    factory = committed_db_session_factory
    with scenario_effects() as effects:
        context = await build_scenario_agent(
            factory,
            trigger="scheduled",
            metadata={"envelope": {"side_effect_policy": "require_approval"}},
        )
        specialist = await add_scenario_delegate(factory, context, tool_names=[effects.name])
        model = scripted_model(
            turns=[
                ToolTurn(
                    (
                        ToolCall(
                            "delegate_to_agent",
                            {
                                "agent_id": AgentReference(
                                    entity_id=str(specialist.id), label=specialist.name
                                ).model_dump(mode="json"),
                                "task": "Perform the reviewed action.",
                            },
                            "delegate",
                        ),
                    )
                ),
                ToolTurn((ToolCall(effects.name, {"value": "review"}, "write"),)),
            ]
        )
        monkeypatch.setattr("services.agents.runtime.loop.build_model", lambda _resolved: model)
        await run_scenario(factory, context, model=model)
        async with factory() as db:
            actor = await db.get(User, context.user_id)
            workspace = await db.get(Workspace, context.workspace_id)
            projection = await get_agent_run_approval_state(
                db, actor=actor, workspace=workspace, run_id=context.run_id
            )
            child = await db.scalar(
                select(AgentRun).where(AgentRun.parent_run_id == context.run_id)
            )
            child_id = child.id
            if child_status == "missing":
                child.deleted = True
            else:
                child.status = child_status
                child.approval_expires_at = None
            await db.commit()
            with pytest.raises(ConflictError) as error:
                await resume_agent_run_stream(
                    db,
                    actor=actor,
                    workspace=workspace,
                    run_id=context.run_id,
                    payload=AgentRunResumeRequest(
                        approval_revision=projection.approval_revision,
                        decisions=[
                            AgentRunResumeDecision(
                                tool_call_id="write",
                                approval_id=projection.approvals[0].approval_id,
                                decision="approved",
                            )
                        ],
                    ),
                )
            assert error.value.details["code"] == "agent_run_resume_requires_recovery"
        async with factory() as db:
            root = await db.get(AgentRun, context.run_id)
            assert root.status == "failed"
            assert root.outcome == "blocked"
            assert root.completion_json["recovery"]
            children = list(
                await db.scalars(select(AgentRun).where(AgentRun.parent_run_id == root.id))
            )
            assert [child.id for child in children] == [child_id]
            assert children[0].status == (
                "awaiting_approval" if child_status == "missing" else child_status
            )
        assert effects.calls == []


async def _park_for_corruption(factory, monkeypatch, effects, target):
    """Parks a direct write, a delegated write, or a workflow on its second write."""
    from services.agents.runtime.entity_references.domain import AgentReference

    context = await build_scenario_agent(
        factory,
        tool_names=[] if target == "delegated" else [effects.name],
        trigger="scheduled",
        metadata={"envelope": {"side_effect_policy": "require_approval"}},
    )
    write = ToolCall(effects.name, {"value": "first"}, "write")
    if target == "delegated":
        specialist = await add_scenario_delegate(factory, context, tool_names=[effects.name])
        reference = AgentReference(entity_id=str(specialist.id), label=specialist.name)
        turns = [
            ToolTurn(
                (
                    ToolCall(
                        "delegate_to_agent",
                        {"agent_id": reference.model_dump(mode="json"), "task": "Write."},
                        "delegate",
                    ),
                )
            ),
            ToolTurn((write,)),
        ]
    elif target == "nested-decision":
        code = f"await {effects.name}(value='first')\nawait {effects.name}(value='second')\n'done'"
        turns = [ToolTurn((ToolCall(RUN_CODE_TOOL_NAME, {"code": code}, "workflow"),))]
    else:
        turns = [ToolTurn((write,))]
    model = scripted_model(turns=turns)
    monkeypatch.setattr("services.agents.runtime.loop.build_model", lambda _resolved: model)
    parked = await run_scenario(factory, context, model=model)
    assert parked.run.status == "awaiting_approval"
    if target == "nested-decision":
        await close_code_mode_executor()
        parked = await resume_scenario(
            factory,
            context,
            model=model,
            decisions=[ScenarioDecision(tool_call_id="workflow:1", decision="approved")],
        )
        assert parked.run.status == "awaiting_approval"
        await close_code_mode_executor()
    return context


@pytest.mark.parametrize(
    ("target", "invalid"),
    [
        ("direct", "approved"),
        ("delegated", {}),
        ("nested-decision", {"override_args": {"value": "unreviewed"}}),
    ],
    ids=["direct-string", "delegated-empty", "nested-untagged"],
)
async def test_corrupt_saved_decisions_settle_without_replaying_effects(
    committed_db_session_factory, monkeypatch, target, invalid
):
    factory = committed_db_session_factory
    delegation = import_module("services.agents.runtime.delegation.resume_approved_delegate_run")
    adapter = Mock(wraps=delegation._DEFERRED_TOOL_RESULTS_ADAPTER)
    monkeypatch.setattr(delegation, "_DEFERRED_TOOL_RESULTS_ADAPTER", adapter)
    queued = []
    monkeypatch.setattr(
        run_task_registry, "spawn", lambda _id, coroutine, **_kwargs: queued.append(coroutine)
    )
    with scenario_effects() as effects:
        context = await _park_for_corruption(factory, monkeypatch, effects, target)
        executed = list(effects.calls)
        model = scripted_model(turns=["Finished."])
        monkeypatch.setattr("services.agents.runtime.loop.build_model", lambda _resolved: model)
        try:
            async with factory() as db:
                actor = await db.get(User, context.user_id)
                workspace = await db.get(Workspace, context.workspace_id)
                projection = await get_agent_run_approval_state(
                    db, actor=actor, workspace=workspace, run_id=context.run_id
                )
                [leaf] = projection.approvals
                payload = AgentRunResumeRequest(
                    approval_revision=projection.approval_revision,
                    decisions=[
                        AgentRunResumeDecision(
                            approval_id=leaf.approval_id,
                            tool_call_id=leaf.tool_call_id,
                            decision="approved",
                        )
                    ],
                )
                await resume_agent_run_stream(
                    db, actor=actor, workspace=workspace, run_id=context.run_id, payload=payload
                )
            async with factory() as db:
                root = await db.get(AgentRun, context.run_id)
                metadata = deepcopy(root.metadata_json)
                results = metadata[CONTINUATION_KEY]["deferred_tool_results"]
                if target == "delegated":
                    [delegate] = results["metadata"].values()
                    results = delegate["child_deferred_tool_results"]
                if target == "nested-decision":
                    [workflow] = results["metadata"].values()
                    workflow["code_mode_decision"] = invalid
                else:
                    [call_id] = results["approvals"]
                    results["approvals"][call_id] = invalid
                root.metadata_json = metadata
                await db.commit()
            await close_code_mode_executor()
            assert len(queued) == 1
            await queued[0]
            if target == "delegated":
                adapter.validate_python.assert_called_once_with(results)
            else:
                adapter.validate_python.assert_not_called()
            async with factory() as db:
                root = await db.get(AgentRun, context.run_id)
                assert root.status == "failed"
                assert root.outcome == "blocked"
                assert root.error_code == "agent_run_resume_requires_recovery"
                assert CONTINUATION_KEY not in (root.metadata_json or {})
                evidence = deepcopy(root.completion_json)
                if target == "nested-decision":
                    assert any(
                        action["tool_call_id"] == "workflow:1" and action["status"] == "completed"
                        for action in evidence["recovery"]["actions"]
                    )
                children = list(
                    await db.scalars(select(AgentRun).where(AgentRun.parent_run_id == root.id))
                )
                assert all(child.status == "failed" for child in children)
                with pytest.raises(ConflictError):
                    await resume_agent_run_stream(
                        db, actor=actor, workspace=workspace, run_id=context.run_id, payload=payload
                    )
                await db.rollback()
            async with factory() as db:
                assert (await db.get(AgentRun, context.run_id)).completion_json == evidence
            assert len(queued) == 1
            assert effects.calls == executed
        finally:
            for coroutine in queued:
                coroutine.close()
            await close_code_mode_executor()


async def test_shutdown_of_delegated_continuation_settles_linked_schedule(
    committed_db_session_factory, monkeypatch
):
    from pydantic_ai.models.function import FunctionModel

    from models.agent import AgentSchedule, AgentScheduleRun
    from services.agents.runtime.entity_references.domain import AgentReference

    factory = committed_db_session_factory
    queued = []
    entered = asyncio.Event()

    async def waiting_provider(_messages, _info):
        entered.set()
        await asyncio.Event().wait()
        yield "unreachable"

    with scenario_effects() as effects:
        context = await build_scenario_agent(
            factory,
            trigger="scheduled",
            metadata={"envelope": {"side_effect_policy": "require_approval"}},
        )
        specialist = await add_scenario_delegate(factory, context, tool_names=[effects.name])
        reference = AgentReference(entity_id=str(specialist.id), label=specialist.name)
        code = f"await {effects.name}(value='first')\nawait {effects.name}(value='second')\n'done'"
        model = scripted_model(
            turns=[
                ToolTurn(
                    (
                        ToolCall(
                            "delegate_to_agent",
                            {"agent_id": reference.model_dump(mode="json"), "task": "Write."},
                            "delegate",
                        ),
                    )
                ),
                ToolTurn((ToolCall(RUN_CODE_TOOL_NAME, {"code": code}, "workflow"),)),
            ]
        )
        monkeypatch.setattr("services.agents.runtime.loop.build_model", lambda _resolved: model)
        parked = await run_scenario(factory, context, model=model)
        assert parked.run.status == "awaiting_approval"
        await close_code_mode_executor()
        waiting = FunctionModel(stream_function=waiting_provider)
        monkeypatch.setattr("services.agents.runtime.loop.build_model", lambda _resolved: waiting)
        monkeypatch.setattr(
            run_task_registry, "spawn", lambda _id, coroutine, **_kwargs: queued.append(coroutine)
        )
        task = None
        try:
            for round_number in (1, 2):
                async with factory() as db:
                    actor = await db.get(User, context.user_id)
                    workspace = await db.get(Workspace, context.workspace_id)
                    projection = await get_agent_run_approval_state(
                        db, actor=actor, workspace=workspace, run_id=context.run_id
                    )
                    if round_number == 2:
                        now = datetime.now(UTC)
                        schedule = AgentSchedule(
                            agent_id=context.agent_id,
                            user_id=context.user_id,
                            workspace_id=context.workspace_id,
                            schedule_type="once",
                            run_once_at=now,
                        )
                        db.add(schedule)
                        await db.flush()
                        schedule_run = AgentScheduleRun(
                            schedule_id=schedule.id,
                            workspace_id=context.workspace_id,
                            user_id=context.user_id,
                            agent_id=context.agent_id,
                            scheduled_for=now,
                            status="awaiting_approval",
                            conversation_id=context.conversation_id,
                            agent_run_id=context.run_id,
                        )
                        db.add(schedule_run)
                        await db.commit()
                        schedule_run_id = schedule_run.id
                    [leaf] = projection.approvals
                    await resume_agent_run_stream(
                        db,
                        actor=actor,
                        workspace=workspace,
                        run_id=context.run_id,
                        payload=AgentRunResumeRequest(
                            approval_revision=projection.approval_revision,
                            decisions=[
                                AgentRunResumeDecision(
                                    approval_id=leaf.approval_id,
                                    tool_call_id=leaf.tool_call_id,
                                    decision="approved",
                                )
                            ],
                        ),
                    )
                task = asyncio.create_task(queued[-1])
                if round_number == 1:
                    await asyncio.wait_for(task, timeout=30)
                    assert [value for _, value in effects.calls] == ["first"]
                    await close_code_mode_executor()
            await asyncio.wait_for(entered.wait(), timeout=30)
            assert [value for _, value in effects.calls] == ["first", "second"]
            task.cancel("shutdown")
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, timeout=30)
            async with factory() as db:
                root = await db.get(AgentRun, context.run_id)
                child = await db.scalar(select(AgentRun).where(AgentRun.parent_run_id == root.id))
                linked = await db.get(AgentScheduleRun, schedule_run_id)
                assert root.status == child.status == "failed"
                assert root.outcome == "blocked"
                assert linked.status == "terminal_failed"
                assert linked.last_error_code == "agent_run_resume_requires_recovery"
                assert {
                    action["tool_call_id"]
                    for action in root.completion_json["recovery"]["actions"]
                    if action["status"] == "completed"
                } >= {"workflow:1", "workflow:2"}
            assert [value for _, value in effects.calls] == ["first", "second"]
        finally:
            if task is not None and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            for coroutine in queued:
                coroutine.close()
            await close_code_mode_executor()
