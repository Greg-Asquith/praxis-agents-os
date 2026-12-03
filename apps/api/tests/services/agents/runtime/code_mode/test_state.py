# apps/api/tests/services/agents/runtime/code_mode/test_state.py

import copy
import json
from uuid import uuid4

import pytest
from pydantic import ValidationError

from core.settings import Settings
from models.agent_run import AgentRun
from services.agents.runtime.code_mode.state import (
    CODE_MODE_MONTY_VERSION,
    CODE_MODE_STATE_EFFECT_LIMIT,
    CODE_MODE_STATE_METADATA_KEY,
    CODE_MODE_STATE_TAINT_SOURCE_LIMIT,
    CODE_MODE_STATE_TRACE_LIMIT,
    CodeModeStateError,
    append_executed_effect,
    build_code_mode_state_metadata,
    load_code_mode_state,
)

MAX_BYTES = 1024
MAX_STATE_BYTES = 2 * 1024 * 1024


def _run() -> AgentRun:
    return AgentRun(
        id=uuid4(),
        conversation_id=uuid4(),
        agent_id=uuid4(),
        workspace_id=uuid4(),
        user_id=uuid4(),
        trigger="interactive",
        status="running",
        metadata_json={"kept": True},
    )


def _metadata(run: AgentRun) -> dict:
    return build_code_mode_state_metadata(
        run=run,
        outer_tool_call_id="workflow-1",
        nested_call_id="workflow-1:2",
        pending_call_id=0,
        code="await update(value=2)",
        reason="Approval required",
        snapshot=b"snapshot",
        executed_call_count=2,
        elapsed_seconds=1.25,
        executed_effects=[
            {"nested_call_id": "workflow-1:1", "tool_name": "update", "args_sha256": "abc"}
        ],
        nested_trace=[
            {
                "order": 1,
                "tool_call_id": "workflow-1:1",
                "parent_tool_call_id": "workflow-1",
                "tool_name": "update",
                "args_sha256": "abc",
                "summary": "Update",
                "status": "succeeded",
                "excerpt": "done",
            }
        ],
        tainted=True,
        taint_sources=[{"source_kind": "integration", "source_ref": "row-1"}],
        taint_sources_overflow=1,
        output="before approval\n",
        output_truncated=False,
        snapshot_max_bytes=MAX_BYTES,
        state_max_bytes=MAX_STATE_BYTES,
    )


def test_code_mode_state_round_trip_including_taint_and_effects() -> None:
    run = _run()
    run.metadata_json = _metadata(run)

    state = load_code_mode_state(run, outer_tool_call_id="workflow-1", snapshot_max_bytes=MAX_BYTES)

    assert state.snapshot == b"snapshot"
    assert state.consumed_budget.nested_calls == 2
    assert state.executed_effects[0].tool_name == "update"
    assert state.tainted is True
    assert state.taint_sources[0]["source_ref"] == "row-1"
    assert state.output == "before approval\n"
    assert state.output_truncated is False
    assert (
        run.metadata_json[CODE_MODE_STATE_METADATA_KEY]["monty_version"] == CODE_MODE_MONTY_VERSION
    )


@pytest.mark.parametrize(
    ("mutate", "reason"),
    [
        (lambda run: run.metadata_json.pop(CODE_MODE_STATE_METADATA_KEY), "missing_key"),
        (
            lambda run: run.metadata_json[CODE_MODE_STATE_METADATA_KEY].update(version=999),
            "schema_mismatch",
        ),
        (
            lambda run: run.metadata_json[CODE_MODE_STATE_METADATA_KEY].update(
                monty_version="0.0.0"
            ),
            "monty_version_mismatch",
        ),
        (
            lambda run: run.metadata_json[CODE_MODE_STATE_METADATA_KEY].update(snapshot_b64="%%%"),
            "snapshot_corrupt",
        ),
        (
            lambda run: run.metadata_json[CODE_MODE_STATE_METADATA_KEY].update(run_id=str(uuid4())),
            "schema_mismatch",
        ),
    ],
)
def test_load_failure_has_typed_reason(mutate, reason: str) -> None:
    run = _run()
    run.metadata_json = copy.deepcopy(_metadata(run))
    mutate(run)

    with pytest.raises(CodeModeStateError) as exc_info:
        load_code_mode_state(run, snapshot_max_bytes=MAX_BYTES)

    assert exc_info.value.reason == reason


def test_snapshot_bound_is_applied_before_base64_storage() -> None:
    run = _run()
    with pytest.raises(CodeModeStateError) as exc_info:
        build_code_mode_state_metadata(
            run=run,
            outer_tool_call_id="outer",
            nested_call_id="nested",
            pending_call_id=0,
            code="pass",
            reason=None,
            snapshot=b"x" * 11,
            executed_call_count=0,
            elapsed_seconds=0,
            executed_effects=[],
            nested_trace=[],
            output="",
            output_truncated=False,
            snapshot_max_bytes=10,
            state_max_bytes=MAX_STATE_BYTES,
        )
    assert run.metadata_json == {"kept": True}
    assert exc_info.value.reason == "snapshot_too_large"


def test_maximum_state_is_trimmed_to_the_aggregate_bound() -> None:
    snapshot_max_bytes = 512 * 1024
    output_max_chars = 8_000
    run = _run()
    metadata = build_code_mode_state_metadata(
        run=run,
        outer_tool_call_id="outer",
        nested_call_id="nested",
        pending_call_id=0,
        code="await write(value='x')",
        reason="Approval required",
        snapshot=b"x" * snapshot_max_bytes,
        executed_call_count=CODE_MODE_STATE_TRACE_LIMIT,
        elapsed_seconds=60,
        executed_effects=[
            {
                "nested_call_id": f"call-{index}",
                "tool_name": "write",
                "args_sha256": "a" * 64,
            }
            for index in range(CODE_MODE_STATE_EFFECT_LIMIT)
        ],
        nested_trace=[
            {
                "order": index + 1,
                "tool_call_id": f"call-{index}",
                "parent_tool_call_id": "outer",
                "tool_name": "write",
                "args_sha256": "a" * 64,
                "summary": "Write",
                "status": "succeeded",
                "excerpt": "completed",
                "presentation_result": {"content": "p" * (256 * 1024)},
            }
            for index in range(CODE_MODE_STATE_TRACE_LIMIT)
        ],
        taint_sources=[
            {"source_kind": "integration", "source_ref": f"source-{index}"}
            for index in range(CODE_MODE_STATE_TAINT_SOURCE_LIMIT)
        ],
        output="o" * output_max_chars,
        output_truncated=True,
        snapshot_max_bytes=snapshot_max_bytes,
        state_max_bytes=MAX_STATE_BYTES,
    )

    serialized = json.dumps(metadata[CODE_MODE_STATE_METADATA_KEY]).encode()
    assert len(serialized) <= MAX_STATE_BYTES
    trace = metadata[CODE_MODE_STATE_METADATA_KEY]["nested_trace"]
    assert trace[0]["presentation_truncated"] is True
    assert "presentation_result" not in trace[0]
    assert trace[-1]["presentation_result"]["content"]
    assert "presentation_truncated" not in trace[-1]


def test_state_that_cannot_fit_after_presentation_trimming_fails_closed() -> None:
    run = _run()
    with pytest.raises(CodeModeStateError) as exc_info:
        build_code_mode_state_metadata(
            run=run,
            outer_tool_call_id="outer",
            nested_call_id="nested",
            pending_call_id=0,
            code="await read()",
            reason=None,
            snapshot=b"snapshot",
            executed_call_count=0,
            elapsed_seconds=0,
            executed_effects=[],
            nested_trace=[],
            snapshot_max_bytes=MAX_BYTES,
            state_max_bytes=10,
        )
    assert exc_info.value.reason == "snapshot_too_large"


def test_effect_ledger_append_is_bounded() -> None:
    effects = ()
    for index in range(CODE_MODE_STATE_EFFECT_LIMIT):
        effects = append_executed_effect(
            effects,
            nested_call_id=f"nested-{index}",
            tool_name="write",
            args_sha256=str(index),
        )
    with pytest.raises(ValueError, match="ledger exceeds"):
        append_executed_effect(
            effects, nested_call_id="overflow", tool_name="write", args_sha256="x"
        )


def test_session_cap_must_leave_room_in_the_snapshot_for_the_running_script() -> None:
    with pytest.raises(ValidationError, match="AGENT_CODE_MODE_SESSION_MAX_BYTES"):
        Settings(
            AGENT_CODE_MODE_SESSION_MAX_BYTES=512 * 1024,
            AGENT_CODE_MODE_SNAPSHOT_MAX_BYTES=512 * 1024,
        )
