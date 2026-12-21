# apps/api/services/agents/runtime/code_mode/bridge.py

"""Bridge Monty external functions through Pydantic AI's nested-call seam."""

from __future__ import annotations

import asyncio
import json
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import monotonic
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ValidationError
from pydantic_ai import (
    ApprovalRequired,
    CallDeferred,
    ModelRetry,
    RunContext,
    ToolDenied,
    ToolFailed,
    ToolReturn,
)
from pydantic_ai.exceptions import ToolFailedError
from pydantic_ai.messages import BinaryContent, ToolCallPart, ToolReturnPart
from pydantic_ai.tool_manager import ToolManager
from pydantic_ai.toolsets import FunctionToolset

from core.settings import settings
from services.agent_runs.utils import denial_message_for_model
from services.agents.runtime.approver_changes import APPROVER_CHANGES_METADATA_KEY
from services.agents.runtime.code_mode.approval import (
    CODE_MODE_DECISION_KEY,
    build_code_mode_approval_metadata,
)
from services.agents.runtime.code_mode.executor import (
    MontyExecutor,
    QueuedCall,
    ScriptExecution,
    ScriptFailedError,
    ScriptSuspension,
    SessionDropReason,
    get_code_mode_executor,
)
from services.agents.runtime.code_mode.metadata import (
    CODE_MODE_DERIVED_FROM_UNTRUSTED_METADATA_KEY,
    CODE_MODE_HANDLER_STARTED_METADATA_KEY,
    CODE_MODE_PARENT_TOOL_CALL_METADATA_KEY,
    CODE_MODE_PENDING_AUDIT_RECORDED_ATTR,
    CODE_MODE_READ_SOURCES_METADATA_KEY,
    CODE_MODE_TAINT_SOURCES_METADATA_KEY,
    QUERY_DATASETS_TOOL_NAME,
    RUN_CODE_TOOL_NAME,
)
from services.agents.runtime.code_mode.state import (
    CODE_MODE_STATE_EFFECT_LIMIT,
    CODE_MODE_STATE_METADATA_KEY,
    CodeModeExecutedEffect,
    CodeModeResumeRequiresRecoveryError,
    CodeModeSession,
    CodeModeState,
    CodeModeStateError,
    build_code_mode_state_metadata,
    classify_snapshot_load_failure,
    clear_code_mode_state_metadata,
    load_code_mode_state,
)
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.dispatch import (
    PUBLIC_RESULT_METADATA_KEY,
    RESULT_PREVIEW_METADATA_KEY,
    cleanup_staged_tool_content,
    digest_args,
    public_result_max_chars,
    record_invocation,
    transcript_preview,
)
from services.agents.runtime.stream_protocol import (
    ToolCallEvent,
    ToolResultEvent,
    WorkflowStateEvent,
)
from services.agents.runtime.structured_results import result_json
from services.agents.runtime.tools.contract import TOOL_EFFECT_WRITE
from services.agents.runtime.tools.registry import (
    has_selected_account,
    resolve_runtime_tool_definition,
)
from services.agents.runtime.untrusted import UntrustedContent, UntrustedNode
from services.audit_events.enums import AuditStatus
from utils.json_safe import json_safe_value

CODE_MODE_TRACE_METADATA_KEY = "code_mode_trace"
CODE_MODE_TAINT_SOURCE_LIMIT = 32
CODE_MODE_TRACE_EXCERPT_MAX_CHARS = 1_000
_OMITTED_PRESENTATION = object()
_CUT_SHORT_KEY = "cut_short"
_MAX_CUT_SHORT_ACCOUNTS = 5
_SESSION_TOO_LARGE_NOTE = (
    "This script's variables were too large to keep, so the next script starts fresh. "
    "Assign None to large values you no longer need and return smaller summaries."
)
_SESSION_RESET_NOTE = "The sandbox was reset, so variables from earlier scripts are gone."
_SESSION_KEPT_NOTE = (
    "This script's variables are still available. Return a smaller summary of them "
    "without calling the tools again."
)


@dataclass(frozen=True)
class CodeModeBoundaryError(Exception):
    """A model-authored call failed safely at the sandbox value boundary."""

    tool_name: str
    detail: str

    def __str__(self) -> str:
        return f"{self.tool_name}: {self.detail}"


@dataclass
class _TaintState:
    sources: list[dict[str, str]] = field(default_factory=list)
    overflow: int = 0
    _seen: set[tuple[str, str]] = field(default_factory=set)

    @property
    def tainted(self) -> bool:
        return bool(self.sources) or self.overflow > 0

    def observe(self, value: Any) -> None:
        for source_kind, source_ref in _find_untrusted_sources(value):
            key = (source_kind, source_ref)
            if key in self._seen:
                continue
            self._seen.add(key)
            if len(self.sources) < CODE_MODE_TAINT_SOURCE_LIMIT:
                self.sources.append({"source_kind": source_kind, "source_ref": source_ref})
            else:
                self.overflow += 1


class CodeModeBridge:
    """Serially dispatch nested calls through the parent's prepared capability tree."""

    def __init__(
        self,
        *,
        ctx: RunContext[RuntimeDeps],
        manager: ToolManager[RuntimeDeps],
        outer_tool_call_id: str,
        max_nested_calls: int,
        value_max_bytes: int,
        result_max_bytes: int,
        call_count: int = 0,
        trace: list[dict[str, Any]] | None = None,
        executed_effects: list[CodeModeExecutedEffect] | None = None,
        taint_sources: list[dict[str, str]] | None = None,
        taint_sources_overflow: int = 0,
        continued_session: bool | None = None,
    ) -> None:
        self._ctx = ctx
        self._manager = manager
        self._outer_tool_call_id = outer_tool_call_id
        self._max_nested_calls = max_nested_calls
        self._presentation_bytes = 0
        self._value_max_bytes = value_max_bytes
        self._result_max_bytes = result_max_bytes
        self._call_count = call_count
        self._lock = asyncio.Lock()
        self._taint = _TaintState()
        self._observe_sources(taint_sources or ())
        self._taint.overflow = taint_sources_overflow
        self._trace = list(trace or ())
        self._trace_started: dict[str, float] = {}
        self._executed_effects = list(executed_effects or ())
        self._session_trace: dict[str, Any] = (
            {"continued": continued_session} if continued_session is not None else {}
        )

    @classmethod
    async def create(
        cls,
        *,
        ctx: RunContext[RuntimeDeps],
        wrapped_toolset: FunctionToolset[RuntimeDeps],
        outer_tool_call_id: str,
        max_nested_calls: int | None = None,
        value_max_bytes: int | None = None,
        result_max_bytes: int | None = None,
        state: CodeModeState | None = None,
        session: CodeModeSession | None = None,
    ) -> CodeModeBridge:
        """Prepare the nested manager, seeding taint from a paused script or the run's session."""
        parent_manager = ctx.tool_manager
        if parent_manager is None:
            raise RuntimeError("Code mode requires a prepared parent ToolManager")
        manager = ToolManager(
            toolset=wrapped_toolset,
            root_capability=parent_manager.root_capability,
            ctx=ctx,
            # The step filter doesn't reach this toolset, so apply the same rule here.
            tools={
                name: tool
                for name, tool in (await wrapped_toolset.get_tools(ctx)).items()
                if has_selected_account(ctx.deps, name)
            },
            default_max_retries=parent_manager.default_max_retries,
        )
        resolved_value_max_bytes = (
            value_max_bytes
            if value_max_bytes is not None
            else settings.AGENT_CODE_MODE_VALUE_MAX_BYTES
        )
        taint = state if state is not None else session
        return cls(
            ctx=ctx,
            manager=manager,
            outer_tool_call_id=outer_tool_call_id,
            max_nested_calls=(
                max_nested_calls
                if max_nested_calls is not None
                else settings.AGENT_CODE_MODE_MAX_NESTED_CALLS
            ),
            value_max_bytes=resolved_value_max_bytes,
            result_max_bytes=min(
                (
                    result_max_bytes
                    if result_max_bytes is not None
                    else settings.AGENT_CODE_MODE_RESULT_MAX_BYTES
                ),
                resolved_value_max_bytes,
            ),
            call_count=state.executed_call_count if state is not None else 0,
            trace=list(state.nested_trace) if state is not None else None,
            executed_effects=list(state.executed_effects) if state is not None else None,
            taint_sources=list(taint.taint_sources) if taint is not None else None,
            taint_sources_overflow=taint.taint_sources_overflow if taint is not None else 0,
            continued_session=(
                session.state is not None if state is None and session is not None else None
            ),
        )

    @property
    def trace(self) -> list[dict[str, Any]]:
        return list(self._trace)

    @property
    def executed_effects(self) -> list[CodeModeExecutedEffect]:
        return list(self._executed_effects)

    def external_lookup(self) -> dict[str, Any]:
        """Expose only prepared wrapped tools as awaitable sandbox functions."""
        tools = self._manager.tools
        if tools is None:
            raise RuntimeError("Code-mode ToolManager was not prepared")
        return {name: self._external_function(name) for name in tools}

    def keep_session(
        self,
        session: CodeModeSession,
        state: bytes | None,
        *,
        dropped: SessionDropReason | None = None,
    ) -> str | None:
        """Keep what the script left for the next script, with its taint, or say why it can't."""
        if state is not None and len(state) > settings.AGENT_CODE_MODE_SESSION_MAX_BYTES:
            state, dropped = None, "too_large"
        if state is None:
            session.clear()
        else:
            # Taint stays with the data, including data a failed script read.
            session.state = state
            session.taint_sources = tuple(self._taint.sources)
            session.taint_sources_overflow = self._taint.overflow
        self._session_trace.update(bytes=len(state) if state is not None else None, dropped=dropped)
        if dropped is None:
            return None
        return _SESSION_TOO_LARGE_NOTE if dropped == "too_large" else _SESSION_RESET_NOTE

    def finalize(self, execution: ScriptExecution, *, note: str | None = None) -> ToolReturn:
        """Validate the outbound value and preserve sticky taint on result and output."""
        result = _normalize_boundary_value(
            execution.result,
            tool_name=RUN_CODE_TOOL_NAME,
            max_bytes=self._result_max_bytes,
            too_large=(
                f"the script's result exceeds the {self._result_max_bytes:,}-byte result limit. "
                "Return a smaller summary, such as totals, counts, or the top rows"
            ),
        )
        output: Any = execution.output
        if self._taint.tainted:
            result = _tainted_node(self._outer_tool_call_id, result)
            if output:
                output = _tainted_node(self._outer_tool_call_id, output)

        return_value: Any = result
        note = "\n".join(filter(None, (note, self._cut_short_note()))) or None
        if output or note:
            # Wrap only when there is more to say, so ordinary results keep their shape.
            return_value = {"result": result}
            if output:
                return_value["output"] = output
            if note:
                return_value["note"] = note
        metadata = self._trace_metadata(
            calls=list(self._trace), output_truncated=execution.output_truncated
        )
        if changes := self._approver_changes():
            # Dispatch moves this beside the model's result once the output checks pass.
            metadata[APPROVER_CHANGES_METADATA_KEY] = changes
        return ToolReturn(return_value=return_value, metadata=metadata)

    def failure(
        self,
        message: str,
        *,
        output: str,
        output_truncated: bool,
        session_names: tuple[str, ...] = (),
        note: str | None = None,
    ) -> ToolFailedError:
        """Build a failed result that tells the model which nested calls already ran."""
        content: Any = _failure_text(
            message,
            calls=[(entry, *self._write_state(entry)) for entry in self._trace],
            output=output,
            output_truncated=output_truncated,
            approver_changes=self._approver_changes(),
            session_names=() if note else session_names,
            note="\n".join(filter(None, (note, self._cut_short_note()))) or None,
        )
        # The error or a print may quote untrusted data the script read.
        if self._taint.tainted:
            content = _tainted_node(self._outer_tool_call_id, content)
        return ToolFailedError(
            ToolReturnPart(
                tool_name=RUN_CODE_TOOL_NAME,
                content=content,
                tool_call_id=self._outer_tool_call_id,
                outcome="failed",
                metadata=self._trace_metadata(
                    calls=_settled_trace(self._trace), output_truncated=output_truncated
                ),
            )
        )

    def _approver_changes(self) -> str | None:
        """Names each nested call the approver changed, in the order the script made them."""
        notes = [
            f"{entry['tool_name']}: {entry[APPROVER_CHANGES_METADATA_KEY]}"
            for entry in self._trace
            if isinstance(entry.get(APPROVER_CHANGES_METADATA_KEY), str)
        ]
        return "\n".join(notes) or None

    def _record_cut_short(self, trace_entry: dict[str, Any], result: Any) -> None:
        """Marks a call that returned only part of its rows.

        Tools without a row list are left out: `read_file` is cut short whenever a script
        asks for one range.
        """
        tool_name = trace_entry["tool_name"]
        definition = resolve_runtime_tool_definition(
            tool_name, _workspace_definitions(self._ctx.deps)
        )
        if definition is None or definition.preview_list_path is None:
            return
        if cut_short := _cut_short_call(tool_name, result):
            trace_entry[_CUT_SHORT_KEY] = cut_short

    def _cut_short_note(self) -> str | None:
        """Says which results lacked rows, because a script can leave their flags out."""
        reports: dict[str, None] = {}
        notes: list[str] = []
        query_cut_short = False
        for entry in self._trace:
            if not isinstance(cut_short := entry.get(_CUT_SHORT_KEY), str):
                continue
            if entry["tool_name"] == QUERY_DATASETS_TOOL_NAME:
                query_cut_short = True
            else:
                reports[cut_short] = None
        if reports:
            notes.append(
                f"These calls stopped at a row limit: {'; '.join(reports)}. Rows past it weren't "
                "fetched and aren't in a saved dataset, so totals from these rows are partial."
            )
        if query_cut_short:
            notes.append(
                "A query_datasets call returned only its first rows. The dataset still holds "
                "them all, so total and rank in SQL."
            )
        return "\n".join(notes) or None

    def _trace_metadata(
        self, *, calls: list[dict[str, Any]], output_truncated: bool
    ) -> dict[str, Any]:
        return {
            CODE_MODE_TRACE_METADATA_KEY: {
                "tainted": self._taint.tainted,
                "taint_sources": list(self._taint.sources),
                "taint_sources_overflow": self._taint.overflow,
                "output_truncated": output_truncated,
                "calls": calls,
                **({"session": dict(self._session_trace)} if self._session_trace else {}),
            }
        }

    def _write_state(self, entry: Mapping[str, Any]) -> tuple[bool, bool]:
        """Return whether a traced call is a write, and whether its handler started."""
        definition = resolve_runtime_tool_definition(
            str(entry.get("tool_name")), _workspace_definitions(self._ctx.deps)
        )
        if definition is None or definition.effect != TOOL_EFFECT_WRITE:
            return False, False
        started = any(
            effect.nested_call_id == entry.get("tool_call_id") for effect in self._executed_effects
        )
        return True, started

    def _external_function(self, tool_name: str):
        async def call(*args: Any, **kwargs: Any) -> Any:
            if args:
                raise CodeModeBoundaryError(
                    tool_name,
                    "tool arguments must be passed by keyword",
                )
            return await self._call_tool(tool_name, kwargs)

        call.__name__ = tool_name
        return call

    async def _call_tool(self, tool_name: str, args: Mapping[str, Any]) -> Any:
        async with self._lock:
            if self._call_count >= self._max_nested_calls:
                raise CodeModeBoundaryError(
                    tool_name,
                    f"nested call limit of {self._max_nested_calls} was exhausted",
                )
            self._call_count += 1
            normalized_args = _normalize_boundary_value(
                dict(args),
                tool_name=tool_name,
                max_bytes=self._value_max_bytes,
            )
            call = ToolCallPart(
                tool_name=tool_name,
                args=normalized_args,
                tool_call_id=f"{self._outer_tool_call_id}:{self._call_count}",
            )
            args_sha256, args_bytes = digest_args(normalized_args)
            trace_entry = {
                "order": self._call_count,
                "tool_call_id": call.tool_call_id,
                "parent_tool_call_id": self._outer_tool_call_id,
                "tool_name": tool_name,
                "args_sha256": args_sha256,
                "summary": _tool_summary(
                    tool_name,
                    _workspace_definitions(self._ctx.deps),
                ),
                "status": "running",
                "excerpt": None,
                "started_at": datetime.now(UTC).isoformat(),
            }
            self._trace.append(trace_entry)
            self._trace_started[call.tool_call_id] = monotonic()
            await self._ctx.deps.sink.emit(
                ToolCallEvent(
                    tool_call_id=call.tool_call_id,
                    parent_tool_call_id=self._outer_tool_call_id,
                    name=tool_name,
                    args=_event_args(normalized_args, args_bytes),
                ),
            )
            definition = resolve_runtime_tool_definition(
                tool_name,
                _workspace_definitions(self._ctx.deps),
            )
            if (
                self._taint.tainted
                and definition is not None
                and definition.effect == TOOL_EFFECT_WRITE
            ):
                await self._record_pending_audit(
                    call=call,
                    args=normalized_args,
                    args_sha256=args_sha256,
                    args_bytes=args_bytes,
                    provider=definition.provider,
                )
                error = CodeModeBoundaryError(tool_name, "tool requires approval")
                await self._record_nested_failure(trace_entry, error, status="pending")
                raise ApprovalRequired(
                    metadata=build_code_mode_approval_metadata(
                        outer_tool_call_id=self._outer_tool_call_id,
                        nested_call=call,
                        reason="This action was derived from untrusted data and needs review.",
                        derived_from_untrusted=True,
                        taint_sources=list(self._taint.sources),
                    )
                )
            call_metadata = {
                CODE_MODE_PARENT_TOOL_CALL_METADATA_KEY: self._outer_tool_call_id,
                CODE_MODE_DERIVED_FROM_UNTRUSTED_METADATA_KEY: self._taint.tainted,
                CODE_MODE_TAINT_SOURCES_METADATA_KEY: list(self._taint.sources),
            }
            try:
                result = await self._handle_call(call, metadata=call_metadata)
            except (ApprovalRequired, CallDeferred) as exc:
                pending_audit_recorded = (
                    isinstance(exc, ApprovalRequired)
                    and getattr(exc, CODE_MODE_PENDING_AUDIT_RECORDED_ATTR, False) is True
                )
                if not pending_audit_recorded:
                    await self._record_pending_audit(
                        call=call,
                        args=normalized_args,
                        args_sha256=args_sha256,
                        args_bytes=args_bytes,
                        provider=definition.provider if definition is not None else "core",
                    )
                error = CodeModeBoundaryError(tool_name, "tool requires approval")
                await self._record_nested_failure(trace_entry, error, status="pending")
                raise ApprovalRequired(
                    metadata=build_code_mode_approval_metadata(
                        outer_tool_call_id=self._outer_tool_call_id,
                        nested_call=call,
                        reason="This script needs approval to continue.",
                        derived_from_untrusted=self._taint.tainted,
                        taint_sources=list(self._taint.sources),
                    )
                ) from exc
            except (ValidationError, ModelRetry, ToolFailed) as exc:
                if call_metadata.get(CODE_MODE_HANDLER_STARTED_METADATA_KEY) is True:
                    self._record_effect(call=call, args_sha256=args_sha256)
                error = CodeModeBoundaryError(tool_name, str(exc))
                await self._record_nested_failure(trace_entry, error, status="failed")
                raise error from exc
            except asyncio.CancelledError:
                await self._record_interrupted_call(
                    trace_entry, call=call, args_sha256=args_sha256, metadata=call_metadata
                )
                raise
            except Exception as exc:
                if call_metadata.get(CODE_MODE_HANDLER_STARTED_METADATA_KEY) is True:
                    self._record_effect(call=call, args_sha256=args_sha256)
                await self._record_nested_failure(
                    trace_entry, CodeModeBoundaryError(tool_name, str(exc)), status="failed"
                )
                raise

            if isinstance(result, ToolDenied):
                error = CodeModeBoundaryError(tool_name, str(result))
                await self._record_nested_failure(trace_entry, error, status="denied")
                raise error
            try:
                normalized_result, presentation_result = self._nested_result_values(
                    tool_name=tool_name, result=result
                )
            except CodeModeBoundaryError as exc:
                self._record_effect(call=call, args_sha256=args_sha256)
                await self._record_nested_failure(trace_entry, exc, status="failed")
                raise
            self._record_cut_short(trace_entry, normalized_result)
            trace_entry["status"] = "succeeded"
            trace_entry["excerpt"] = _bounded_excerpt(normalized_result)
            self._finish_trace_timing(trace_entry)
            # ToolReturn metadata is persisted and streamed to the application but
            # never enters model context. Bound oversized nested payloads so neither
            # SSE frames nor persisted transcripts carry multi-megabyte raw reports.
            emitted_result = self._retain_presentation(trace_entry, presentation_result)
            self._record_effect(call=call, args_sha256=args_sha256)
            await self._ctx.deps.sink.emit(
                ToolResultEvent(
                    tool_call_id=call.tool_call_id,
                    parent_tool_call_id=self._outer_tool_call_id,
                    name=tool_name,
                    result=emitted_result,
                ),
            )
            return normalized_result

    async def _handle_call(
        self, call: ToolCallPart, *, metadata: dict[str, Any], approved: bool = False
    ) -> Any:
        """Runs a nested call, keeping the taint its tool reports even when it fails."""
        try:
            return await self._manager.handle_call(
                call, approved=approved, metadata=metadata, wrap_validation_errors=False
            )
        finally:
            self._observe_sources(metadata.get(CODE_MODE_READ_SOURCES_METADATA_KEY, ()))

    def _observe_sources(self, sources: Iterable[Mapping[str, str]]) -> None:
        for source in sources:
            self._taint.observe(
                UntrustedNode(
                    source_kind=source["source_kind"], source_ref=source["source_ref"], content=""
                )
            )

    async def settle_pending_decision(
        self,
        *,
        state: CodeModeState,
        decision_metadata: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Consume one trusted nested decision and return Monty's settlement mapping."""
        raw_decision = decision_metadata.get(CODE_MODE_DECISION_KEY)
        if not isinstance(raw_decision, Mapping):
            raise CodeModeStateError("schema_mismatch", "Code Mode continuation has no decision")
        nested_call_id = raw_decision.get("nested_tool_call_id")
        effective_args = raw_decision.get("effective_args")
        args_sha256 = raw_decision.get("args_sha256")
        decision = raw_decision.get("decision")
        if (
            nested_call_id != state.nested_call_id
            or not isinstance(effective_args, Mapping)
            or not isinstance(args_sha256, str)
            or decision not in {"approved", "denied"}
        ):
            raise CodeModeStateError("schema_mismatch", "Code Mode continuation decision is stale")
        computed_digest, _ = digest_args(dict(effective_args))
        if computed_digest != args_sha256:
            raise CodeModeStateError("schema_mismatch", "Code Mode continuation arguments changed")
        tool_name = str(decision_metadata.get("nested_tool_name") or "")
        if not tool_name:
            raise CodeModeStateError("schema_mismatch", "Code Mode continuation tool is missing")
        call = ToolCallPart(
            tool_name=tool_name,
            args=dict(effective_args),
            tool_call_id=state.nested_call_id,
        )
        if decision == "denied":
            message = raw_decision.get("message")
            reason = raw_decision.get("reason")
            denial_message = message if isinstance(message, str) else denial_message_for_model(None)
            self._mark_trace(
                state.nested_call_id,
                status="denied",
                result=denial_message,
                decision_reason=reason if isinstance(reason, str) else None,
            )
            await self._ctx.deps.sink.emit(
                ToolResultEvent(
                    tool_call_id=state.nested_call_id,
                    parent_tool_call_id=self._outer_tool_call_id,
                    name=tool_name,
                    result={
                        "status": "denied",
                        "error": denial_message,
                        **({"reason": reason} if isinstance(reason, str) else {}),
                    },
                    outcome="denied",
                ),
            )
            return {
                "exc_type": "PermissionError",
                "message": denial_message,
            }

        call_metadata = {
            CODE_MODE_PARENT_TOOL_CALL_METADATA_KEY: self._outer_tool_call_id,
            CODE_MODE_DERIVED_FROM_UNTRUSTED_METADATA_KEY: self._taint.tainted,
            CODE_MODE_TAINT_SOURCES_METADATA_KEY: list(self._taint.sources),
        }
        # Resume runs in a fresh process; time only the approved settlement execution.
        self._trace_entry(state.nested_call_id)["started_at"] = datetime.now(UTC).isoformat()
        self._trace_started[state.nested_call_id] = monotonic()
        try:
            result = await self._handle_call(call, metadata=call_metadata, approved=True)
        except asyncio.CancelledError:
            await self._record_interrupted_call(
                self._trace_entry(state.nested_call_id),
                call=call,
                args_sha256=args_sha256,
                metadata=call_metadata,
            )
            raise
        except CodeModeStateError:
            raise
        except (ValidationError, ModelRetry, ToolFailed) as exc:
            if call_metadata.get(CODE_MODE_HANDLER_STARTED_METADATA_KEY) is True:
                self._record_effect(call=call, args_sha256=args_sha256)
            error = CodeModeBoundaryError(tool_name, str(exc))
            await self._record_nested_failure(
                self._trace_entry(state.nested_call_id), error, status="failed"
            )
            return {"exc_type": "RuntimeError", "message": str(error)}
        except Exception as exc:
            if call_metadata.get(CODE_MODE_HANDLER_STARTED_METADATA_KEY) is True:
                self._record_effect(call=call, args_sha256=args_sha256)
            error = CodeModeBoundaryError(tool_name, str(exc))
            await self._record_nested_failure(
                self._trace_entry(state.nested_call_id), error, status="failed"
            )
            return {"exc_type": "RuntimeError", "message": str(error)}
        if isinstance(result, ToolDenied):
            return {"exc_type": "PermissionError", "message": str(result)}
        try:
            normalized, presentation = self._nested_result_values(
                tool_name=tool_name, result=result
            )
        except CodeModeBoundaryError as exc:
            self._record_effect(call=call, args_sha256=args_sha256)
            await self._record_nested_failure(
                self._trace_entry(state.nested_call_id), exc, status="failed"
            )
            return {"exc_type": "RuntimeError", "message": str(exc)}
        emitted = self._mark_trace(
            state.nested_call_id,
            status="succeeded",
            result=normalized,
            presentation_result=presentation,
        )
        self._record_cut_short(self._trace_entry(state.nested_call_id), normalized)
        changes = raw_decision.get(APPROVER_CHANGES_METADATA_KEY)
        if isinstance(changes, str):
            self._trace_entry(state.nested_call_id)[APPROVER_CHANGES_METADATA_KEY] = changes
        self._record_effect(call=call, args_sha256=args_sha256)
        await self._ctx.deps.sink.emit(
            ToolResultEvent(
                tool_call_id=call.tool_call_id,
                parent_tool_call_id=self._outer_tool_call_id,
                name=tool_name,
                result=emitted,
            ),
        )
        return {"return_value": normalized}

    def _trace_entry(self, tool_call_id: str) -> dict[str, Any]:
        for entry in reversed(self._trace):
            if entry.get("tool_call_id") == tool_call_id:
                return entry
        raise CodeModeStateError("schema_mismatch", "Code Mode nested trace entry is missing")

    async def _record_pending_audit(
        self,
        *,
        call: ToolCallPart,
        args: Mapping[str, Any],
        args_sha256: str,
        args_bytes: int,
        provider: str,
    ) -> None:
        if not hasattr(self._ctx.deps, "workspace"):
            return
        await record_invocation(
            deps=self._ctx.deps,
            tool_name=call.tool_name,
            tool_provider=provider,
            status=AuditStatus.PENDING,
            args=args,
            args_sha256=args_sha256,
            args_bytes=args_bytes,
            started=None,
            tool_call_id=call.tool_call_id,
            parent_tool_call_id=self._outer_tool_call_id,
            outcome="approval_requested",
            approval_ref=call.tool_call_id,
            derived_from_untrusted=self._taint.tainted,
            taint_sources=list(self._taint.sources),
        )

    def _nested_result_values(self, *, tool_name: str, result: Any) -> tuple[Any, Any]:
        presentation_result: Any = None
        has_public_result = False
        if isinstance(result, ToolReturn):
            if _has_binary_or_multimodal_content(result.content):
                raise CodeModeBoundaryError(
                    tool_name, "binary or multimodal ToolReturn content cannot enter the sandbox"
                )
            metadata = result.metadata if isinstance(result.metadata, dict) else {}
            if RESULT_PREVIEW_METADATA_KEY in metadata:
                has_public_result = True
                presentation_result = metadata[RESULT_PREVIEW_METADATA_KEY] or _OMITTED_PRESENTATION
            elif PUBLIC_RESULT_METADATA_KEY in metadata:
                has_public_result = True
                presentation_result = _to_json_value(metadata[PUBLIC_RESULT_METADATA_KEY])
            result = result.return_value
        self._taint.observe(result)
        normalized = _normalize_boundary_value(
            result, tool_name=tool_name, max_bytes=self._value_max_bytes
        )
        if has_public_result:
            return normalized, presentation_result
        return normalized, self._bound_presentation_result(tool_name, normalized)

    def _bound_presentation_result(self, tool_name: str, normalized: Any) -> Any:
        """Keeps live and saved nested presentation copies within the transcript budget."""
        definition = resolve_runtime_tool_definition(
            tool_name, _workspace_definitions(self._ctx.deps)
        )
        if len(result_json(normalized)) <= public_result_max_chars(definition):
            return normalized
        if not isinstance(normalized, (dict, list)):
            return _OMITTED_PRESENTATION
        return transcript_preview(definition, normalized) or _OMITTED_PRESENTATION

    def _finish_trace_timing(self, entry: dict[str, Any]) -> None:
        started = self._trace_started.pop(str(entry.get("tool_call_id")), None)
        if started is not None:
            entry["duration_ms"] = max(1, int((monotonic() - started) * 1000))

    def _mark_trace(
        self,
        tool_call_id: str,
        *,
        status: str,
        result: Any,
        presentation_result: Any | None = None,
        decision_reason: str | None = None,
    ) -> Any:
        for entry in reversed(self._trace):
            if entry.get("tool_call_id") == tool_call_id:
                entry["status"] = status
                entry["excerpt"] = _bounded_excerpt(result)
                self._finish_trace_timing(entry)
                emitted: Any = None
                if status == "succeeded":
                    emitted = self._retain_presentation(
                        entry, result if presentation_result is None else presentation_result
                    )
                if decision_reason is not None:
                    entry["decision_reason"] = decision_reason
                return emitted
        return None

    def _retain_presentation(self, entry: dict[str, Any], value: Any) -> Any:
        """Keeps a nested result for the transcript until one script's results fill the ceiling."""
        if value is _OMITTED_PRESENTATION:
            entry["presentation_truncated"] = True
            return entry["excerpt"]
        size = len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())
        if self._presentation_bytes + size > settings.AGENT_CODE_MODE_STATE_MAX_BYTES:
            entry["presentation_truncated"] = True
            return entry["excerpt"]
        self._presentation_bytes += size
        entry["presentation_result"] = value
        return value

    def _record_effect(self, *, call: ToolCallPart, args_sha256: str) -> None:
        definition = resolve_runtime_tool_definition(
            call.tool_name,
            _workspace_definitions(self._ctx.deps),
        )
        if definition is not None and definition.effect == TOOL_EFFECT_WRITE:
            self._executed_effects.append(
                CodeModeExecutedEffect(call.tool_call_id, call.tool_name, args_sha256)
            )

    async def _record_interrupted_call(
        self,
        trace_entry: dict[str, Any],
        *,
        call: ToolCallPart,
        args_sha256: str,
        metadata: Mapping[str, Any],
    ) -> None:
        # A handler stopped mid-call may have acted, so recovery treats it as executed.
        if metadata.get(CODE_MODE_HANDLER_STARTED_METADATA_KEY) is True:
            self._record_effect(call=call, args_sha256=args_sha256)
        await self._record_nested_failure(
            trace_entry,
            CodeModeBoundaryError(call.tool_name, "stopped before the result came back"),
            status="cancelled",
        )

    async def _record_nested_failure(
        self,
        trace_entry: dict[str, Any],
        error: BaseException,
        *,
        status: str,
    ) -> None:
        excerpt = _bounded_excerpt(str(error))
        trace_entry["status"] = status
        trace_entry["excerpt"] = excerpt
        self._finish_trace_timing(trace_entry)
        await self._ctx.deps.sink.emit(
            ToolResultEvent(
                tool_call_id=trace_entry["tool_call_id"],
                parent_tool_call_id=self._outer_tool_call_id,
                name=trace_entry["tool_name"],
                result={"status": status, "error": excerpt},
            ),
        )


async def execute_code_mode_workflow(
    *,
    ctx: RunContext[RuntimeDeps],
    wrapped_toolset: FunctionToolset[RuntimeDeps],
    outer_tool_call_id: str,
    code: str,
    reason: str | None = None,
    restart: bool = False,
    executor: MontyExecutor | None = None,
) -> ToolReturn:
    """Execute one tool workflow against a wrapped per-run catalog."""
    await ctx.deps.sink.emit(
        WorkflowStateEvent(tool_call_id=outer_tool_call_id, state="started"),
    )
    closing = WorkflowStateEvent(tool_call_id=outer_tool_call_id, state="cancelled")
    try:
        result, closing = await _run_workflow(
            ctx=ctx,
            wrapped_toolset=wrapped_toolset,
            outer_tool_call_id=outer_tool_call_id,
            code=code,
            reason=reason,
            restart=restart,
            executor=executor,
        )
        return result
    except ApprovalRequired:
        closing = WorkflowStateEvent(tool_call_id=outer_tool_call_id, state="suspended")
        raise
    except ToolFailedError as exc:
        closing = WorkflowStateEvent(
            tool_call_id=outer_tool_call_id,
            state="failed",
            error_excerpt=_bounded_excerpt(str(exc.__cause__ or exc)),
        )
        raise
    except Exception as exc:
        closing = WorkflowStateEvent(
            tool_call_id=outer_tool_call_id,
            state="failed",
            error_excerpt=_bounded_excerpt(str(exc)),
        )
        raise
    finally:
        await ctx.deps.sink.emit(closing)


async def _run_workflow(
    *,
    ctx: RunContext[RuntimeDeps],
    wrapped_toolset: FunctionToolset[RuntimeDeps],
    outer_tool_call_id: str,
    code: str,
    reason: str | None,
    restart: bool,
    executor: MontyExecutor | None,
) -> tuple[ToolReturn, WorkflowStateEvent]:
    decision_metadata = (
        ctx.tool_call_metadata if isinstance(ctx.tool_call_metadata, Mapping) else {}
    )
    state = await _load_continuation(
        deps=ctx.deps,
        outer_tool_call_id=outer_tool_call_id,
        decision_metadata=decision_metadata,
    )
    if isinstance(state, ToolReturn):
        return _failed_outcome(outer_tool_call_id, state)
    session = ctx.deps.code_mode_session
    if restart and state is None:
        session.clear()
    bridge = await CodeModeBridge.create(
        ctx=ctx,
        wrapped_toolset=wrapped_toolset,
        outer_tool_call_id=outer_tool_call_id,
        state=state,
        session=session if state is None else None,
    )
    resolved_executor = executor or await get_code_mode_executor()
    started = monotonic()
    if state is None:
        try:
            execution = await resolved_executor.execute(
                code, external_lookup=bridge.external_lookup(), session=session.state
            )
        except ScriptFailedError as exc:
            raise bridge.failure(
                str(exc),
                output=exc.output,
                output_truncated=exc.output_truncated,
                session_names=exc.session_names,
                note=bridge.keep_session(session, exc.session, dropped=exc.session_dropped),
            ) from exc
        elapsed_seconds = monotonic() - started
    else:
        execution = await _resume_script(
            deps=ctx.deps,
            bridge=bridge,
            executor=resolved_executor,
            state=state,
            decision_metadata=decision_metadata,
        )
        if isinstance(execution, ToolReturn):
            return _failed_outcome(outer_tool_call_id, execution)
        elapsed_seconds = state.consumed_budget.elapsed_seconds + monotonic() - started
        if isinstance(execution, ScriptExecution):
            _clear_code_mode_state(ctx.deps.run)
    note: str | None = None
    try:
        if isinstance(execution, ScriptSuspension):
            refused = await _suspend_script(
                deps=ctx.deps,
                bridge=bridge,
                execution=execution,
                outer_tool_call_id=outer_tool_call_id,
                code=code,
                reason=reason,
                elapsed_seconds=elapsed_seconds,
            )
            return _failed_outcome(outer_tool_call_id, refused)
        note = bridge.keep_session(session, execution.session)
        result = bridge.finalize(execution, note=note)
    except CodeModeBoundaryError as exc:
        # An oversized final value leaves the data in the session, so only the summary is redone.
        if note is None and isinstance(execution, ScriptExecution) and session.state is not None:
            note = _SESSION_KEPT_NOTE
        raise bridge.failure(
            str(exc),
            output=execution.output,
            output_truncated=execution.output_truncated,
            note=note,
        ) from exc
    return result, WorkflowStateEvent(
        tool_call_id=outer_tool_call_id,
        state="completed",
        **({"output_excerpt": _bounded_excerpt(execution.output)} if execution.output else {}),
    )


async def _load_continuation(
    *,
    deps: RuntimeDeps,
    outer_tool_call_id: str,
    decision_metadata: Mapping[str, Any],
) -> CodeModeState | ToolReturn | None:
    """Return the saved state this call resumes, a redraft result, or None for a new script."""
    run_metadata = getattr(deps.run, "metadata_json", None)
    raw_persisted_state = (
        run_metadata.get(CODE_MODE_STATE_METADATA_KEY)
        if isinstance(run_metadata, Mapping)
        else None
    )
    persisted_state_matches_call = (
        isinstance(raw_persisted_state, Mapping)
        and raw_persisted_state.get("outer_tool_call_id") == outer_tool_call_id
    )
    if CODE_MODE_DECISION_KEY not in decision_metadata and not persisted_state_matches_call:
        return None
    raw_decision = decision_metadata.get(CODE_MODE_DECISION_KEY)
    raw_state_nested_call_id = (
        raw_persisted_state.get("nested_call_id")
        if isinstance(raw_persisted_state, Mapping)
        else None
    )
    decision_matches_state = (
        not isinstance(raw_state_nested_call_id, str)
        or not raw_state_nested_call_id
        or (
            isinstance(raw_decision, Mapping)
            and raw_state_nested_call_id == raw_decision.get("nested_tool_call_id")
        )
    )
    if (
        isinstance(raw_decision, Mapping)
        and raw_decision.get("decision") == "denied"
        and decision_matches_state
    ):
        await _settle_denied_decision_evidence(
            deps=deps,
            outer_tool_call_id=outer_tool_call_id,
            decision_metadata=decision_metadata,
        )
    try:
        state = load_code_mode_state(
            deps.run,
            outer_tool_call_id=outer_tool_call_id,
            snapshot_max_bytes=settings.AGENT_CODE_MODE_SNAPSHOT_MAX_BYTES,
        )
    except CodeModeStateError as exc:
        effects, evidence_valid = _recoverable_effects(deps.run.metadata_json)
        await _cleanup_unclaimable_approved_content(
            deps=deps,
            decision_metadata=decision_metadata,
        )
        _clear_code_mode_state(deps.run)
        if effects or not evidence_valid:
            raise CodeModeResumeRequiresRecoveryError(exc.reason, tuple(effects)) from exc
        return _redraft_result(exc.reason)
    if not isinstance(raw_decision, Mapping):
        _clear_code_mode_state(deps.run)
        if state.executed_effects:
            raise CodeModeResumeRequiresRecoveryError("schema_mismatch", state.executed_effects)
        return _redraft_result("schema_mismatch")
    return state


async def _resume_script(
    *,
    deps: RuntimeDeps,
    bridge: CodeModeBridge,
    executor: MontyExecutor,
    state: CodeModeState,
    decision_metadata: Mapping[str, Any],
) -> ScriptExecution | ScriptSuspension | ToolReturn:
    """Settle the saved decision and continue the script, or degrade safely."""
    remaining = max(
        0.001,
        settings.AGENT_CODE_MODE_TIMEOUT_SECONDS - state.consumed_budget.elapsed_seconds,
    )

    async def settle_pending() -> dict[str, Any]:
        # Label operational failures during settlement as resume crashes, not corrupt snapshots.
        try:
            return await bridge.settle_pending_decision(
                state=state,
                decision_metadata=decision_metadata,
            )
        except (asyncio.CancelledError, CodeModeStateError):
            raise
        except Exception as exc:
            raise CodeModeStateError(
                "resume_crash",
                f"Code Mode settlement failed after restore: {type(exc).__name__}",
            ) from exc

    try:
        return await executor.resume(
            state.snapshot,
            pending_call_id=state.pending_call_id,
            queued_calls=state.queued_calls,
            external_lookup=bridge.external_lookup(),
            settle_pending=settle_pending,
            timeout_seconds=remaining,
            prior_output=state.output,
            prior_output_truncated=state.output_truncated,
        )
    except Exception as exc:
        failure = (
            exc if isinstance(exc, CodeModeStateError) else classify_snapshot_load_failure(exc)
        )
        await _cleanup_unclaimable_approved_content(
            deps=deps,
            decision_metadata=decision_metadata,
        )
        _clear_code_mode_state(deps.run)
        completed_effects = tuple(bridge.executed_effects)
        if completed_effects:
            raise CodeModeResumeRequiresRecoveryError(
                failure.reason,
                completed_effects,
            ) from exc
        return _redraft_result(failure.reason)


async def _suspend_script(
    *,
    deps: RuntimeDeps,
    bridge: CodeModeBridge,
    execution: ScriptSuspension,
    outer_tool_call_id: str,
    code: str,
    reason: str | None,
    elapsed_seconds: float,
) -> ToolReturn:
    """Save the paused script and raise its approval, or return why it can't pause."""
    # One durable suspension per run: refuse to overwrite another workflow's snapshot.
    current_metadata = getattr(deps.run, "metadata_json", None)
    existing_state = (
        current_metadata.get(CODE_MODE_STATE_METADATA_KEY)
        if isinstance(current_metadata, Mapping)
        else None
    )
    if (
        isinstance(existing_state, Mapping)
        and existing_state.get("outer_tool_call_id") != outer_tool_call_id
    ):
        return ToolReturn(
            return_value={
                "status": "failed",
                "error": (
                    "Another script is already paused for approval in this run. "
                    "Retry after that decision, or call the tool directly."
                ),
            }
        )
    raw_approval_metadata = execution.approval.metadata
    if not isinstance(raw_approval_metadata, dict):
        raise CodeModeBoundaryError(RUN_CODE_TOOL_NAME, "nested approval metadata is invalid")
    approval_metadata = {
        **raw_approval_metadata,
        "executed_effects": [effect.__dict__ for effect in bridge.executed_effects],
    }
    try:
        deps.run.metadata_json = build_code_mode_state_metadata(
            run=deps.run,
            outer_tool_call_id=outer_tool_call_id,
            nested_call_id=str(approval_metadata.get("nested_tool_call_id") or ""),
            pending_call_id=execution.pending_call_id,
            queued_calls=[
                _queued_call_record(call, max_bytes=bridge._value_max_bytes)
                for call in execution.queued_calls
            ],
            code=code,
            reason=reason,
            snapshot=execution.snapshot,
            executed_call_count=bridge._call_count,
            elapsed_seconds=elapsed_seconds,
            executed_effects=[effect.__dict__ for effect in bridge.executed_effects],
            nested_trace=_settled_trace(bridge.trace),
            tainted=bridge._taint.tainted,
            taint_sources=bridge._taint.sources,
            taint_sources_overflow=bridge._taint.overflow,
            output=execution.output,
            output_truncated=execution.output_truncated,
            snapshot_max_bytes=settings.AGENT_CODE_MODE_SNAPSHOT_MAX_BYTES,
            state_max_bytes=settings.AGENT_CODE_MODE_STATE_MAX_BYTES,
        )
    except CodeModeStateError as exc:
        _clear_code_mode_state(deps.run)
        await _record_failed_suspension_audit(
            deps=deps,
            outer_tool_call_id=outer_tool_call_id,
            approval_metadata=approval_metadata,
        )
        if bridge.executed_effects:
            raise CodeModeResumeRequiresRecoveryError(
                exc.reason,
                tuple(bridge.executed_effects),
            ) from exc
        return ToolReturn(
            return_value={
                "status": "failed",
                "error": "The script state was too large to pause on. Call the tool directly.",
            }
        )
    raise ApprovalRequired(metadata=approval_metadata)


def _queued_call_record(call: QueuedCall, *, max_bytes: int) -> dict[str, Any]:
    """Save a not-yet-started call, keeping the boundary failure it would raise."""
    record: dict[str, Any] = {"call_id": call.call_id, "function_name": call.function_name}
    if call.error is not None:
        return {**record, "error": call.error}
    if call.args:
        error = CodeModeBoundaryError(
            call.function_name, "tool arguments must be passed by keyword"
        )
        return {**record, "error": str(error)}
    try:
        kwargs = _normalize_boundary_value(
            call.kwargs, tool_name=call.function_name, max_bytes=max_bytes
        )
    except CodeModeBoundaryError as exc:
        return {**record, "error": str(exc)}
    return {**record, "kwargs": kwargs}


def _settled_trace(trace: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Save a call an error left running or cancelled as failed."""
    return [
        {**entry, "status": "failed"} if entry["status"] in {"running", "cancelled"} else entry
        for entry in trace
    ]


def _failure_text(
    message: str,
    *,
    calls: list[tuple[Mapping[str, Any], bool, bool]],
    output: str,
    output_truncated: bool,
    approver_changes: str | None,
    session_names: tuple[str, ...],
    note: str | None,
) -> str:
    lines = [f"The script failed: {message}"]
    if calls:
        lines.append("Tool calls the script made before it failed. Don't repeat a write that ran:")
        lines.extend(
            f"- {entry['tool_name']}: {_call_outcome(entry['status'], write=write, started=started)}"
            for entry, write, started in calls
        )
    if approver_changes:
        lines.append(approver_changes)
    if output:
        lines.append(
            "Printed before the failure (cut short):"
            if output_truncated
            else "Printed before the failure:"
        )
        lines.append(output)
    if session_names:
        lines.append(f"Variables you can still use: {', '.join(session_names)}")
    if note:
        lines.append(note)
    return "\n".join(lines)


def _call_outcome(status: str, *, write: bool, started: bool) -> str:
    kind = "write" if write else "read"
    if status == "succeeded":
        return f"{kind}, succeeded"
    if started:
        # The handler started, so the write may have reached the provider.
        return "write, may have run"
    if status in {"running", "cancelled"}:
        return f"{kind}, stopped"
    return f"{kind}, {status}"


def _failed_outcome(
    outer_tool_call_id: str, result: ToolReturn
) -> tuple[ToolReturn, WorkflowStateEvent]:
    error = result.return_value.get("error") if isinstance(result.return_value, dict) else None
    return result, WorkflowStateEvent(
        tool_call_id=outer_tool_call_id,
        state="failed",
        error_excerpt=_bounded_excerpt(error) if isinstance(error, str) else None,
    )


async def _settle_denied_decision_evidence(
    *,
    deps: RuntimeDeps,
    outer_tool_call_id: str,
    decision_metadata: Mapping[str, Any],
) -> None:
    raw_decision = decision_metadata.get(CODE_MODE_DECISION_KEY)
    if not isinstance(raw_decision, Mapping):
        return
    nested_call_id = raw_decision.get("nested_tool_call_id")
    effective_args = raw_decision.get("effective_args")
    args_sha256 = raw_decision.get("args_sha256")
    tool_name = decision_metadata.get("nested_tool_name")
    if (
        not isinstance(nested_call_id, str)
        or not nested_call_id
        or not isinstance(effective_args, Mapping)
        or not isinstance(args_sha256, str)
        or not args_sha256
        or not isinstance(tool_name, str)
        or not tool_name
    ):
        return
    computed_digest, args_bytes = digest_args(dict(effective_args))
    if computed_digest != args_sha256 or not hasattr(deps, "workspace"):
        return
    definition = resolve_runtime_tool_definition(
        tool_name,
        _workspace_definitions(deps),
    )
    await record_invocation(
        deps=deps,
        tool_name=tool_name,
        tool_provider=definition.provider if definition is not None else "core",
        status=AuditStatus.DENIED,
        args=dict(effective_args),
        args_sha256=args_sha256,
        args_bytes=args_bytes,
        started=None,
        tool_call_id=nested_call_id,
        parent_tool_call_id=outer_tool_call_id,
        outcome="denied_approval",
        approval_ref=nested_call_id,
        error_code="ToolDenied",
        denial_reason=(
            str(raw_decision["reason"]) if isinstance(raw_decision.get("reason"), str) else None
        ),
    )
    await cleanup_staged_tool_content(
        deps=deps,
        tool_name=tool_name,
        args=dict(effective_args),
    )


async def _cleanup_unclaimable_approved_content(
    *,
    deps: RuntimeDeps,
    decision_metadata: Mapping[str, Any],
) -> None:
    raw_decision = decision_metadata.get(CODE_MODE_DECISION_KEY)
    tool_name = decision_metadata.get("nested_tool_name")
    if (
        not isinstance(raw_decision, Mapping)
        or raw_decision.get("decision") != "approved"
        or not isinstance(raw_decision.get("effective_args"), Mapping)
        or not isinstance(tool_name, str)
        or not hasattr(deps, "workspace")
    ):
        return
    await cleanup_staged_tool_content(
        deps=deps,
        tool_name=tool_name,
        args=dict(raw_decision["effective_args"]),
    )


async def _record_failed_suspension_audit(
    *,
    deps: RuntimeDeps,
    outer_tool_call_id: str,
    approval_metadata: Mapping[str, Any],
) -> None:
    nested_call_id = approval_metadata.get("nested_tool_call_id")
    tool_name = approval_metadata.get("nested_tool_name")
    args = approval_metadata.get("nested_args")
    if (
        not hasattr(deps, "workspace")
        or not isinstance(nested_call_id, str)
        or not nested_call_id
        or not isinstance(tool_name, str)
        or not tool_name
        or not isinstance(args, Mapping)
    ):
        return
    args_sha256, args_bytes = digest_args(dict(args))
    definition = resolve_runtime_tool_definition(
        tool_name,
        _workspace_definitions(deps),
    )
    await record_invocation(
        deps=deps,
        tool_name=tool_name,
        tool_provider=definition.provider if definition is not None else "core",
        status=AuditStatus.FAILURE,
        args=dict(args),
        args_sha256=args_sha256,
        args_bytes=args_bytes,
        started=None,
        tool_call_id=nested_call_id,
        parent_tool_call_id=outer_tool_call_id,
        outcome="failed",
        approval_ref=nested_call_id,
        error_code="code_mode_snapshot_too_large",
    )
    await cleanup_staged_tool_content(deps=deps, tool_name=tool_name, args=dict(args))


def _recoverable_effects(metadata: object) -> tuple[list[CodeModeExecutedEffect], bool]:
    if not isinstance(metadata, Mapping):
        return [], True
    raw_state = metadata.get(CODE_MODE_STATE_METADATA_KEY)
    primary_present = CODE_MODE_STATE_METADATA_KEY in metadata
    primary_raw = raw_state.get("executed_effects") if isinstance(raw_state, Mapping) else raw_state
    if isinstance(raw_state, Mapping) and "executed_effects" not in raw_state:
        primary_present = False
    primary = _parse_effect_evidence(
        primary_raw,
        present=primary_present,
    )
    fallback_raw, fallback_present = _approval_effect_evidence(metadata)
    fallback = _parse_effect_evidence(fallback_raw, present=fallback_present)
    combined = _dedupe_effects([*primary[0], *fallback[0]])
    if not primary[1] or not fallback[1]:
        return combined, False
    if primary[2] and fallback[2] and set(primary[0]) != set(fallback[0]):
        return combined, False
    return combined, True


def _parse_effect_evidence(
    raw: object,
    *,
    present: bool,
) -> tuple[list[CodeModeExecutedEffect], bool, bool]:
    if not present:
        return [], True, False
    if not isinstance(raw, list) or len(raw) > CODE_MODE_STATE_EFFECT_LIMIT:
        return [], False, True
    effects: list[CodeModeExecutedEffect] = []
    valid = True
    for item in raw:
        if not isinstance(item, Mapping):
            valid = False
            continue
        values = (item.get("nested_call_id"), item.get("tool_name"), item.get("args_sha256"))
        if not all(isinstance(value, str) and value for value in values):
            valid = False
            continue
        effects.append(CodeModeExecutedEffect(*values))
    return effects, valid, True


def _approval_effect_evidence(metadata: Mapping[str, object]) -> tuple[object, bool]:
    approval_state = metadata.get("approval_state")
    deferred = (
        approval_state.get("deferred_tool_requests")
        if isinstance(approval_state, Mapping)
        else None
    )
    approval_metadata = deferred.get("metadata") if isinstance(deferred, Mapping) else None
    if isinstance(approval_metadata, Mapping):
        for item in approval_metadata.values():
            if isinstance(item, Mapping) and item.get("kind") == "code_mode":
                return item.get("executed_effects"), "executed_effects" in item
    return None, False


def _dedupe_effects(effects: list[CodeModeExecutedEffect]) -> list[CodeModeExecutedEffect]:
    return list(dict.fromkeys(effects))


def _clear_code_mode_state(run: Any) -> None:
    run.metadata_json = clear_code_mode_state_metadata(run)


def _redraft_result(reason: str) -> ToolReturn:
    return ToolReturn(
        return_value={
            "status": "failed",
            "error": (
                "The script could not be restored safely. The approval decision was kept; "
                "redraft the script before trying again."
            ),
            "degradation_reason": reason,
        }
    )


def _normalize_boundary_value(
    value: Any, *, tool_name: str, max_bytes: int, too_large: str | None = None
) -> Any:
    try:
        normalized = _to_json_value(value)
        encoded = json.dumps(
            normalized,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode()
    except (TypeError, ValueError, RecursionError) as exc:
        raise CodeModeBoundaryError(tool_name, "value is not JSON-safe") from exc
    if len(encoded) > max_bytes:
        raise CodeModeBoundaryError(
            tool_name,
            too_large
            or f"value exceeds the {max_bytes:,}-byte sandbox value limit. Ask for less in one "
            "call, such as fewer fields or a shorter date range, and total each part in the script",
        )
    return normalized


def _cut_short_call(tool_name: str, value: Any) -> str | None:
    """Names a call whose result says it is truncated, with the accounts that were.

    The text reaches the model unframed, so it holds no provider text but account IDs.
    """
    if not isinstance(value, Mapping):
        return None
    if value.get("dataset") is True:
        # A saved report keeps its flags beside the description of its rows.
        value = value["metadata"]
        accounts = [(item["_account_id"], item) for item in value.get("accounts", ())]
    else:
        results = value.get("results")
        accounts = [
            (item.get("external_id"), item["data"])
            for item in (results if isinstance(results, list) else ())
            if isinstance(item, Mapping) and isinstance(item.get("data"), Mapping)
        ]
    if value.get("truncated"):
        return tool_name
    cut = [str(account_id) for account_id, data in accounts if data.get("truncated")]
    if not cut:
        return None
    shown = ", ".join(cut[:_MAX_CUT_SHORT_ACCOUNTS])
    more = len(cut) - _MAX_CUT_SHORT_ACCOUNTS
    return f"{tool_name} for {shown}" + (f" and {more} more accounts" if more > 0 else "")


def _to_json_value(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return _to_json_value(value.model_dump(mode="json"))
    if isinstance(value, (UntrustedContent, UntrustedNode)):
        node = (
            value
            if isinstance(value, UntrustedNode)
            else UntrustedNode(
                source_kind=value.source_kind,
                source_ref=value.source_ref,
                content=value.content,
            )
        )
        return node.model_dump(mode="json")
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("non-finite numbers are not JSON-safe")
        return value
    if isinstance(value, Mapping):
        if not all(isinstance(key, str) for key in value):
            raise TypeError("JSON object keys must be strings")
        return {key: _to_json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_json_value(item) for item in value]
    raise TypeError(f"unsupported sandbox boundary type: {type(value).__name__}")


def _find_untrusted_sources(value: Any):
    if isinstance(value, UntrustedContent | UntrustedNode):
        yield value.source_kind, value.source_ref
        return
    if isinstance(value, BaseModel):
        yield from _find_untrusted_sources(value.model_dump(mode="python"))
        return
    if isinstance(value, Mapping):
        if value.get("node") == "praxis_untrusted":
            try:
                node = UntrustedNode.model_validate(value)
            except ValueError:
                pass
            else:
                yield node.source_kind, node.source_ref
                return
        for item in value.values():
            yield from _find_untrusted_sources(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _find_untrusted_sources(item)


def _tainted_node(tool_call_id: str, value: Any) -> UntrustedNode:
    content = (
        value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    )
    return UntrustedNode(
        source_kind="code_mode_workflow",
        source_ref=tool_call_id,
        content=content,
    )


def _has_binary_or_multimodal_content(content: Any) -> bool:
    if content is None or isinstance(content, str):
        return False
    return any(not isinstance(part, str) or isinstance(part, BinaryContent) for part in content)


def _tool_summary(tool_name: str, workspace_definitions=()) -> str:
    definition = resolve_runtime_tool_definition(tool_name, workspace_definitions)
    return (
        definition.label
        if definition is not None and definition.label
        else tool_name.replace("_", " ").title()
    )


def _workspace_definitions(deps):
    return getattr(deps, "workspace_tool_definitions", ())


def _event_args(args: dict[str, Any], args_bytes: int) -> dict[str, Any]:
    """Leaves out the arguments too large to stream, such as the rows of a saved dataset."""
    limit = settings.AGENT_STRUCTURED_RESULT_MAX_CHARS
    if args_bytes <= limit:
        return args
    return {key: value for key, value in args.items() if len(result_json(value)) <= limit}


def _bounded_excerpt(value: Any) -> str:
    safe_value = json_safe_value(value)
    if isinstance(safe_value, str):
        rendered = safe_value
    else:
        rendered = json.dumps(safe_value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if len(rendered) <= CODE_MODE_TRACE_EXCERPT_MAX_CHARS:
        return rendered
    marker = "…[excerpt truncated]…"
    remaining = CODE_MODE_TRACE_EXCERPT_MAX_CHARS - len(marker)
    head = int(remaining * 0.8)
    return f"{rendered[:head]}{marker}{rendered[-(remaining - head) :]}"
