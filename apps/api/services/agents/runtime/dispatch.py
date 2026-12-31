# apps/api/services/agents/runtime/dispatch.py

"""Runtime tool dispatch choke point.

Hook probe findings, re-verified 2026-08-04 against installed
``pydantic-ai`` 2.20.0:
- ``Hooks.on`` exposes ``before_tool_execute``, ``after_tool_execute``,
  ``tool_execute``, ``tool_execute_error``, and ``before_tool_validate``.
- Tool execution hooks receive ``RunContext.deps`` and fire for tools mounted
  through the agent ``tools=[...]`` argument and capability ``tools=[...]``.
- Raising ``ModelRetry`` from a tool-execution hook prevents the tool body from
  running and returns a model-visible retry message.
- Approval-required tools do not fire execution hooks when the approval request
  is created or when a denial is replayed. Approved replay does fire hooks with
  ``ctx.tool_call_approved`` true, so denied approvals are audited from the
  ``execute_run`` resume path.

Mount strategy: an always-loaded ``Hooks`` capability uses ``wrap_tool_execute``
to keep timing, envelope checks, output validation, mutation warnings, and audit
emission in one invocation-local scope. Future instrumentation should wrap this
module rather than adding another interception layer.
"""

import asyncio
import hashlib
import json
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from pydantic_ai import (
    ApprovalRequired,
    DeferredToolRequests,
    DeferredToolResults,
    ModelRetry,
    ToolDenied,
    ToolFailed,
    ToolReturn,
)
from pydantic_ai.exceptions import ToolFailedError, ToolRetryError
from pydantic_ai.messages import (
    ModelMessage,
    NativeToolCallPart,
    NativeToolReturnPart,
    is_multi_modal_content,
)
from pydantic_core import to_jsonable_python
from sqlalchemy import select

from core.exceptions.general import AppValidationError
from core.exceptions.integration import (
    IntegrationError,
    IntegrationFailureDisposition,
    IntegrationUnverifiedMutationError,
)
from core.settings import settings
from models.workspace import WorkspaceMembership
from services.agents.runtime.approver_changes import APPROVER_CHANGES_METADATA_KEY
from services.agents.runtime.code_mode.metadata import (
    CODE_MODE_DERIVED_FROM_UNTRUSTED_METADATA_KEY,
    CODE_MODE_HANDLER_STARTED_METADATA_KEY,
    CODE_MODE_PARENT_TOOL_CALL_METADATA_KEY,
    CODE_MODE_PENDING_AUDIT_RECORDED_ATTR,
    CODE_MODE_READ_SOURCES_METADATA_KEY,
    CODE_MODE_TAINT_SOURCES_METADATA_KEY,
    QUERY_DATASETS_TOOL_NAME,
    RUN_CODE_TOOL_NAME,
    report_untrusted_sources,
)
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.delegation.tool_names import DELEGATION_TOOL_NAMES
from services.agents.runtime.execution_control import (
    InterruptionReason,
    cancellation_reason,
    check_execution_permission,
)
from services.agents.runtime.staged_tool_content import (
    WRITE_FILE_CONTENT_REF_ARG,
    WRITE_FILE_TOOL_NAME,
    delete_staged_write_content,
)
from services.agents.runtime.structured_results import (
    preview_presentation_result,
    preview_structured_result,
    result_json,
)
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_READ,
    TOOL_EFFECT_SCOPE_EXTERNAL,
    TOOL_EFFECT_SCOPE_INTERNAL,
    TOOL_EFFECT_WRITE,
    TOOL_POLICY_APPROVAL,
    RuntimeToolDefinition,
    ToolEffectScope,
)
from services.agents.runtime.tools.permissions import resolve_tool_policy
from services.agents.runtime.tools.registry import (
    RUNTIME_TOOL_CATALOG,
    resolve_runtime_tool_definition,
)
from services.agents.runtime.untrusted import serialize_untrusted_content
from services.agents.vendor_confirmation import VENDOR_CONFIRMATION_KIND
from services.audit_events.enums import AuditStatus
from services.audit_events.tool_events import (
    ToolAuditOutcome,
    record_tool_invocation_audit_event,
)
from services.datasets.save_tool_result import save_tool_result_dataset
from services.datasets.utils import merge_taint_sources
from services.datasets.worker import DatasetQueryError
from services.files.save_tool_result import save_tool_result
from services.integrations.context.utils import sanitize_context_error
from services.workspaces.utils import EDITOR_ROLES, membership_user_is_active
from utils.json_safe import json_safe_value
from utils.tokens import estimate_tokens

Handler = Callable[[Mapping[str, Any]], Awaitable[Any]]

MUTATION_OUTPUT_WARNING = (
    "the external action may have completed - verify before retrying; "
    "tool output did not match the declared schema"
)
READ_OUTPUT_WARNING = "Tool output did not match the declared schema."
ENVELOPE_DENIAL_MESSAGE = "Tool execution denied by this run's side-effect policy."
ARTIFACT_DENIAL_MESSAGE = "This tool can't make a change for an Artifact."
ARTIFACT_RESULT_TOO_LARGE = "The answer is over the size limit for an Artifact or a widget."
ROLE_DENIAL_MESSAGE = "Tool execution denied because your workspace role is read-only."
MEMBERSHIP_DENIAL_MESSAGE = "Tool execution denied because workspace access was revoked."
PUBLIC_RESULT_METADATA_KEY = "public_result"
RESULT_PREVIEW_METADATA_KEY = "result_preview"
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OutputContractError(Exception):
    """Internal signal for a model-visible output-contract retry."""

    retry_message: str
    outcome: ToolAuditOutcome


@dataclass(frozen=True)
class EnvelopeVerdict:
    """Decision made by the server-minted run envelope for one tool call."""

    denied_message: str | None = None
    requires_approval: bool = False
    effect_scope: ToolEffectScope | None = None


@dataclass(frozen=True)
class ResultSize:
    """Measurement and truncation outcome for one tool result."""

    chars: int | None
    truncated: bool = False
    original_chars: int | None = None
    oversized: bool = False
    file_id: str | None = None
    dataset_id: str | None = None

    @property
    def saved(self) -> bool:
        return self.file_id is not None or self.dataset_id is not None


async def retain_structured_result(
    ctx: Any,
    definition: RuntimeToolDefinition | None,
    result: Any,
    *,
    tool_name: str,
    tool_call_id: str,
    parent_tool_call_id: str | None,
) -> tuple[Any, ResultSize] | None:
    """Saves oversized read results before they enter model history or a script."""
    if tool_name == RUN_CODE_TOOL_NAME or (
        definition is not None and definition.effect == TOOL_EFFECT_WRITE
    ):
        return None
    if parent_tool_call_id is not None:
        return await _save_nested_result(ctx, definition, result, tool_call_id=tool_call_id)
    value = result.return_value if isinstance(result, ToolReturn) else result
    if is_multi_modal_content(value) or (
        isinstance(value, list) and any(is_multi_modal_content(item) for item in value)
    ):
        return None
    value = to_jsonable_python(value)
    if not isinstance(value, (dict, list)):
        return None
    limit = (
        definition.max_result_chars
        if definition is not None and definition.max_result_chars is not None
        else settings.AGENT_STRUCTURED_RESULT_MAX_CHARS
    )
    original = result_json(value)
    if len(original) <= limit:
        return None
    public_limit = definition.max_public_result_chars if definition is not None else None
    if public_limit is not None:
        limit = min(limit, public_limit)
    name = f"{tool_name[:180]}-{datetime.now(UTC):%Y%m%dT%H%M%S%f}.json"
    try:
        preview = preview_structured_result(
            value,
            limit=limit,
            preview_rows=settings.AGENT_RESULT_PREVIEW_ROWS,
            list_path=definition.preview_list_path if definition is not None else None,
            file_id=UUID(int=0),
            file_name=name,
        )
        validate_output(definition, preview["data"])
    except ValueError as exc:
        raise OutputContractError(
            retry_message=f"The result is too large to deliver safely. {exc}", outcome="failed"
        ) from exc
    try:
        saved = await save_tool_result(
            ctx.deps,
            tool_name=tool_name,
            tool_call_id=tool_call_id,
            name=name,
            content=original.encode("utf-8"),
        )
    except AppValidationError as exc:
        raise OutputContractError(
            retry_message=f"The result is too large to deliver safely. {exc}", outcome="failed"
        ) from exc
    except Exception as exc:
        raise OutputContractError(
            retry_message=(
                "The result is too large to deliver and its complete data could not be saved. "
                "Narrow the query or try again."
            ),
            outcome="failed",
        ) from exc
    preview["file_id"] = str(saved.file.id)
    preview["file_reference"]["entity_id"] = str(saved.file.id)
    metadata = (
        dict(result.metadata)
        if isinstance(result, ToolReturn) and isinstance(result.metadata, dict)
        else {}
    )
    public = metadata.get(PUBLIC_RESULT_METADATA_KEY, value)
    if public_limit is not None and len(result_json(public)) <= public_limit:
        metadata[PUBLIC_RESULT_METADATA_KEY] = public
    else:
        metadata.pop(PUBLIC_RESULT_METADATA_KEY, None)
    # Streaming always uses the bounded envelope; the complete display channel stays governed.
    metadata[RESULT_PREVIEW_METADATA_KEY] = preview
    bounded = ToolReturn(
        return_value=preview,
        metadata=metadata,
        content=result.content if isinstance(result, ToolReturn) else None,
    )
    prepare_public_result(definition, bounded)
    return bounded, ResultSize(
        chars=len(result_json(preview)),
        original_chars=len(original),
        oversized=True,
        file_id=str(saved.file.id),
    )


def _whole_artifact_result(result: Any) -> tuple[Any, ResultSize]:
    """Keeps what an Artifact run read whole. A script reads it, so it is never cut or saved."""
    value = result.return_value if isinstance(result, ToolReturn) else result
    _value, chars, size = _measured_json(value)
    if size > settings.WIDGET_DATA_MAX_BYTES:
        raise OutputContractError(retry_message=ARTIFACT_RESULT_TOO_LARGE, outcome="failed")
    return result, ResultSize(chars=chars)


def _measured_json(raw: Any) -> tuple[Any, int, int]:
    """Returns a result as JSON values, with its length in characters and in bytes."""
    value = to_jsonable_python(raw)
    encoded = result_json(value)
    return value, len(encoded), len(encoded.encode())


async def _save_nested_result(
    ctx: Any,
    definition: RuntimeToolDefinition | None,
    result: Any,
    *,
    tool_call_id: str,
) -> tuple[ToolReturn, ResultSize] | None:
    """Saves a long report a script read as a dataset, and describes it to the script.

    Only a tool that declares its row list is saved this way. A query's own rows
    stay plain, because the script asked for exactly those.
    """
    if (
        definition is None
        or definition.preview_list_path is None
        or definition.name == QUERY_DATASETS_TOOL_NAME
    ):
        return None
    # Converting and measuring a long report takes long enough to hold up other requests.
    value, original_chars, size = await asyncio.to_thread(
        _measured_json, result.return_value if isinstance(result, ToolReturn) else result
    )
    if not isinstance(value, dict) or size <= settings.AGENT_DATASET_AUTO_SAVE_BYTES:
        return None
    call_metadata = ctx.tool_call_metadata
    try:
        saved = await save_tool_result_dataset(
            ctx.deps,
            tool_name=definition.name,
            tool_call_id=tool_call_id,
            value=value,
            list_path=definition.preview_list_path,
            # A tainted script can put untrusted text in a report through its arguments.
            taint_sources=merge_taint_sources(
                call_metadata.get(CODE_MODE_READ_SOURCES_METADATA_KEY, ()),
                call_metadata.get(CODE_MODE_TAINT_SOURCES_METADATA_KEY, ()),
            ),
        )
    except AppValidationError as exc:
        logger.warning(
            "Could not save a long nested result as a dataset",
            extra={
                "run_id": str(ctx.deps.run.id),
                "tool_name": definition.name,
                "error": type(exc).__name__,
            },
        )
        if size <= settings.AGENT_CODE_MODE_VALUE_MAX_BYTES:
            return None
        # DuckDB's message can quote untrusted cells, so it doesn't reach the script.
        reason = (
            "Its rows can't be stored as a table."
            if isinstance(exc, DatasetQueryError)
            else exc.message
        )
        raise OutputContractError(
            retry_message=(
                "The result is too large for a script and could not be saved as a dataset. "
                f"{reason}"
            ),
            outcome="failed",
        ) from exc
    except Exception as exc:
        raise OutputContractError(
            retry_message=(
                "The result is too large for a script and could not be saved as a dataset. "
                "Narrow the query or try again."
            ),
            outcome="failed",
        ) from exc
    if saved is None:
        return None
    report_untrusted_sources(ctx, saved.dataset.taint_sources)
    metadata = (
        dict(result.metadata)
        if isinstance(result, ToolReturn) and isinstance(result.metadata, dict)
        else {}
    )
    if PUBLIC_RESULT_METADATA_KEY not in metadata:
        # The card shows the report's own first rows, not the description the script gets.
        metadata[RESULT_PREVIEW_METADATA_KEY] = await asyncio.to_thread(
            transcript_preview, definition, value
        )
    return ToolReturn(
        return_value=saved.description,
        metadata=metadata,
        content=result.content if isinstance(result, ToolReturn) else None,
    ), ResultSize(
        chars=len(result_json(saved.description)),
        original_chars=original_chars,
        oversized=True,
        dataset_id=str(saved.dataset.id),
    )


def transcript_preview(
    definition: RuntimeToolDefinition | None, value: Any
) -> dict[str, Any] | None:
    """Returns the leading rows of a nested result for its card, or None when no preview fits."""
    preview = preview_presentation_result(
        value,
        limit=public_result_max_chars(definition),
        preview_rows=settings.AGENT_RESULT_PREVIEW_ROWS,
        list_path=definition.preview_list_path if definition is not None else None,
    )
    if preview is None:
        return None
    try:
        validate_output(definition, preview["data"])
    except OutputContractError:
        return None
    return preview


def public_result_max_chars(definition: RuntimeToolDefinition | None) -> int:
    """Returns the most characters of one result a transcript keeps."""
    if definition is not None and definition.max_public_result_chars is not None:
        return definition.max_public_result_chars
    return settings.AGENT_STRUCTURED_RESULT_MAX_CHARS


def digest_args(args: Mapping[str, Any] | None) -> tuple[str, int]:
    """Return a stable SHA-256 digest and byte count for tool arguments."""
    raw = json.dumps(
        args or {},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode()
    return hashlib.sha256(raw).hexdigest(), len(raw)


def _tool_call_args_for_digest(args: Any) -> Mapping[str, Any]:
    if isinstance(args, Mapping):
        return args
    if isinstance(args, str):
        try:
            parsed = json.loads(args)
        except json.JSONDecodeError:
            return {"args": args}
        if isinstance(parsed, Mapping):
            return parsed
        return {"args": parsed}
    return {"args": args}


def check_envelope(
    definition: RuntimeToolDefinition | None,
    deps: RuntimeDeps,
    *,
    args: Mapping[str, Any] | None = None,
) -> EnvelopeVerdict:
    """Return the run-envelope verdict for a runtime tool."""
    if definition is None:
        return EnvelopeVerdict()
    effect_scope = resolve_effect_scope(definition, args)
    if definition.always_allowed_when_mounted:
        return EnvelopeVerdict(effect_scope=effect_scope)
    if definition.effect == TOOL_EFFECT_WRITE and deps.envelope.side_effect_policy == "deny":
        return EnvelopeVerdict(
            denied_message=ENVELOPE_DENIAL_MESSAGE,
            effect_scope=effect_scope,
        )
    if definition.effect == TOOL_EFFECT_WRITE and deps.envelope.principal == "artifact":
        # Every change an Artifact asks for waits for the person, including an internal one.
        if not definition.supports_approval:
            return EnvelopeVerdict(
                denied_message=ARTIFACT_DENIAL_MESSAGE, effect_scope=effect_scope
            )
        return EnvelopeVerdict(requires_approval=True, effect_scope=effect_scope)
    if (
        definition.effect == TOOL_EFFECT_WRITE
        and effect_scope == TOOL_EFFECT_SCOPE_EXTERNAL
        and deps.envelope.side_effect_policy == "require_approval"
    ):
        return EnvelopeVerdict(requires_approval=True, effect_scope=effect_scope)
    return EnvelopeVerdict(effect_scope=effect_scope)


def resolve_effect_scope(
    definition: RuntimeToolDefinition | None,
    args: Mapping[str, Any] | None,
) -> ToolEffectScope | None:
    """Return the effective scope for one tool call."""
    if definition is None:
        return None
    if definition.effect_scope_resolver is None:
        return definition.effect_scope
    resolved = definition.effect_scope_resolver(dict(args or {}))
    if resolved not in {"internal", "external"}:
        raise RuntimeError(
            f"Runtime tool {definition.name} resolved an invalid effect scope: {resolved!r}"
        )
    return resolved


def validate_output(
    definition: RuntimeToolDefinition | None,
    result: Any,
) -> None:
    """Validate a declared output model or raise a model-visible retry signal."""
    if definition is None or definition.output_model is None:
        return
    try:
        definition.output_model.model_validate(_structured_part(result))
    except ValidationError as exc:
        raise _output_contract_error(definition, str(exc)) from exc


def _structured_part(result: Any) -> Any:
    # A result with images declares its one structured item; the images carry no schema.
    if isinstance(result, list) and any(is_multi_modal_content(item) for item in result):
        structured = [item for item in result if not is_multi_modal_content(item)]
        if len(structured) == 1:
            return structured[0]
    return result


def prepare_public_result(
    definition: RuntimeToolDefinition | None,
    result: ToolReturn,
) -> int | None:
    """Validate and bound explicitly public transcript data before persistence."""
    metadata = result.metadata
    if not isinstance(metadata, dict) or PUBLIC_RESULT_METADATA_KEY not in metadata:
        return None
    if definition is None or definition.max_public_result_chars is None:
        raise _output_contract_error(
            definition,
            "public_result metadata requires an explicit max_public_result_chars declaration",
        )
    try:
        public_result = json_safe_value(to_jsonable_python(metadata[PUBLIC_RESULT_METADATA_KEY]))
    except (TypeError, ValueError, RecursionError) as exc:
        raise _output_contract_error(definition, "public_result metadata is not JSON-safe") from exc
    validate_output(definition, public_result)
    result_chars = _measure_result_chars(public_result)
    if result_chars is None or result_chars > definition.max_public_result_chars:
        raise _output_contract_error(
            definition,
            "public_result metadata exceeds the declared serialized size limit",
        )
    metadata[PUBLIC_RESULT_METADATA_KEY] = public_result
    return result_chars


def _output_contract_error(
    definition: RuntimeToolDefinition | None,
    detail: str,
) -> OutputContractError:
    if definition is not None and definition.effect == TOOL_EFFECT_WRITE:
        return OutputContractError(
            retry_message=f"{MUTATION_OUTPUT_WARNING}: {detail}",
            outcome="unverified_mutation",
        )
    return OutputContractError(
        retry_message=f"{READ_OUTPUT_WARNING} {detail}",
        outcome="failed",
    )


def truncate_result(
    definition: RuntimeToolDefinition | None,
    result: Any,
    *,
    default_limit: int | None,
) -> tuple[Any, ResultSize]:
    """Bound eligible free-text results and measure structured exemptions."""
    limit = definition.max_result_chars if definition is not None else None
    if limit is None:
        limit = default_limit

    result_chars = _measure_result_chars(result)
    if limit is None or result_chars is None or result_chars <= limit:
        return result, ResultSize(chars=result_chars)

    can_truncate = isinstance(result, str) and (
        definition is None or definition.output_model is None
    )
    if not can_truncate:
        return result, ResultSize(chars=result_chars, oversized=True)

    head_chars = int(limit * 0.8)
    tail_chars = limit - head_chars
    elided_chars = result_chars - limit
    elided_tokens = estimate_tokens(result[head_chars : result_chars - tail_chars])
    marker = (
        f"\n\n[Tool result truncated: {elided_chars} characters "
        f"(~{elided_tokens} tokens) elided. Re-run this tool with narrower "
        "arguments, pagination, or an offset to retrieve the missing content.]\n\n"
    )
    tail = result[-tail_chars:] if tail_chars else ""
    truncated_result = f"{result[:head_chars]}{marker}{tail}"
    return truncated_result, ResultSize(
        chars=len(truncated_result),
        truncated=True,
        original_chars=result_chars,
        oversized=True,
    )


def _measure_result_chars(result: Any) -> int | None:
    if isinstance(result, str):
        return len(result)
    try:
        return len(
            json.dumps(
                result,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                default=str,
            )
        )
    except (TypeError, ValueError, RecursionError):
        return None


async def dispatch_tool_execution(
    ctx,
    *,
    call,
    tool_def,
    args: Mapping[str, Any],
    handler: Handler,
) -> Any:
    """Execute one Pydantic AI tool through the Praxis dispatch policy."""
    tool_name = call.tool_name
    definition = resolve_runtime_tool_definition(
        tool_name,
        getattr(ctx.deps, "workspace_tool_definitions", ()),
    )
    tool_provider = _tool_provider(tool_name, definition)
    args_sha256, args_bytes = digest_args(args)
    started = monotonic()
    tool_call_id = call.tool_call_id
    parent_tool_call_id = _parent_tool_call_id(getattr(ctx, "tool_call_metadata", None))
    taint_audit = _taint_audit_details(getattr(ctx, "tool_call_metadata", None))
    approval_ref = call.tool_call_id if getattr(ctx, "tool_call_approved", False) else None

    active_role = await _active_workspace_role(ctx.deps)
    if active_role is None:
        await record_invocation(
            deps=ctx.deps,
            tool_name=tool_name,
            tool_provider=tool_provider,
            status=AuditStatus.DENIED,
            args=args,
            args_sha256=args_sha256,
            args_bytes=args_bytes,
            started=started,
            tool_call_id=tool_call_id,
            parent_tool_call_id=parent_tool_call_id,
            outcome="denied_authorization",
            approval_ref=approval_ref,
            error_code="WorkspaceMembershipRevoked",
            **taint_audit,
        )
        await ctx.deps.db.commit()
        raise ModelRetry(MEMBERSHIP_DENIAL_MESSAGE)

    if (
        definition is not None
        and definition.effect == TOOL_EFFECT_WRITE
        and not definition.always_allowed_when_mounted
        and active_role not in EDITOR_ROLES
    ):
        await record_invocation(
            deps=ctx.deps,
            tool_name=tool_name,
            tool_provider=tool_provider,
            status=AuditStatus.DENIED,
            args=args,
            args_sha256=args_sha256,
            args_bytes=args_bytes,
            started=started,
            tool_call_id=tool_call_id,
            parent_tool_call_id=parent_tool_call_id,
            outcome="denied_authorization",
            approval_ref=approval_ref,
            error_code="WorkspaceRoleDenied",
            **taint_audit,
        )
        await ctx.deps.db.commit()
        raise ModelRetry(ROLE_DENIAL_MESSAGE)

    envelope_verdict = check_envelope(definition, ctx.deps, args=args)
    if envelope_verdict.denied_message is not None:
        await record_invocation(
            deps=ctx.deps,
            tool_name=tool_name,
            tool_provider=tool_provider,
            status=AuditStatus.DENIED,
            args=args,
            args_sha256=args_sha256,
            args_bytes=args_bytes,
            started=started,
            tool_call_id=tool_call_id,
            parent_tool_call_id=parent_tool_call_id,
            outcome="denied_envelope",
            approval_ref=approval_ref,
            **taint_audit,
        )
        await ctx.deps.db.commit()
        raise ModelRetry(envelope_verdict.denied_message)
    if envelope_verdict.requires_approval and not getattr(ctx, "tool_call_approved", False):
        await record_invocation(
            deps=ctx.deps,
            tool_name=tool_name,
            tool_provider=tool_provider,
            status=AuditStatus.PENDING,
            args=args,
            args_sha256=args_sha256,
            args_bytes=args_bytes,
            started=started,
            tool_call_id=tool_call_id,
            parent_tool_call_id=parent_tool_call_id,
            outcome="approval_requested",
            approval_ref=call.tool_call_id,
            **taint_audit,
        )
        approval_required = ApprovalRequired(
            metadata={
                "side_effect_policy": ctx.deps.envelope.side_effect_policy,
                "effect_scope": envelope_verdict.effect_scope,
                "egress": definition.egress,
            }
        )
        setattr(approval_required, CODE_MODE_PENDING_AUDIT_RECORDED_ATTR, True)
        raise approval_required

    # Authorization reads must not hold a connection while the tool awaits a provider.
    await ctx.deps.db.commit()

    try:
        await check_execution_permission(ctx.deps)
        metadata = getattr(ctx, "tool_call_metadata", None)
        if isinstance(metadata, dict) and parent_tool_call_id is not None:
            metadata[CODE_MODE_HANDLER_STARTED_METADATA_KEY] = True
        result = await handler(args)
    except ApprovalRequired as exc:
        if (
            approval_ref is not None
            and (exc.metadata or {}).get("kind") == VENDOR_CONFIRMATION_KIND
        ):
            # An approved call replays the model's arguments, so the answer needs the ones that ran.
            exc.metadata["reviewed_args"] = to_jsonable_python(args)
        await record_invocation(
            deps=ctx.deps,
            tool_name=tool_name,
            tool_provider=tool_provider,
            status=AuditStatus.PENDING,
            args=args,
            args_sha256=args_sha256,
            args_bytes=args_bytes,
            started=started,
            tool_call_id=tool_call_id,
            parent_tool_call_id=parent_tool_call_id,
            outcome="approval_requested",
            approval_ref=call.tool_call_id,
            **taint_audit,
        )
        setattr(exc, CODE_MODE_PENDING_AUDIT_RECORDED_ATTR, True)
        raise
    except asyncio.CancelledError as exc:
        if (
            cancellation_reason(exc, ctx.deps.execution_control)
            == InterruptionReason.REQUESTED_CANCELLATION
        ):
            with suppress(BaseException):
                await record_invocation(
                    deps=ctx.deps,
                    tool_name=tool_name,
                    tool_provider=tool_provider,
                    status=AuditStatus.FAILURE,
                    args=args,
                    args_sha256=args_sha256,
                    args_bytes=args_bytes,
                    started=started,
                    tool_call_id=tool_call_id,
                    parent_tool_call_id=parent_tool_call_id,
                    outcome="cancelled",
                    approval_ref=approval_ref,
                    error_code="CancelledError",
                    **taint_audit,
                )
        raise
    except (ModelRetry, ToolFailed, ToolFailedError, ToolRetryError) as exc:
        await record_invocation(
            deps=ctx.deps,
            tool_name=tool_name,
            tool_provider=tool_provider,
            status=AuditStatus.FAILURE,
            args=args,
            args_sha256=args_sha256,
            args_bytes=args_bytes,
            started=started,
            tool_call_id=tool_call_id,
            parent_tool_call_id=parent_tool_call_id,
            outcome="failed",
            approval_ref=approval_ref,
            error_code=exc.__class__.__name__,
            **taint_audit,
        )
        await _rollback_failed_tool_transaction(ctx.deps)
        raise
    except Exception as exc:
        await record_invocation(
            deps=ctx.deps,
            tool_name=tool_name,
            tool_provider=tool_provider,
            status=AuditStatus.FAILURE,
            args=args,
            args_sha256=args_sha256,
            args_bytes=args_bytes,
            started=started,
            tool_call_id=tool_call_id,
            parent_tool_call_id=parent_tool_call_id,
            outcome="failed",
            approval_ref=approval_ref,
            error_code=exc.__class__.__name__,
            **taint_audit,
        )
        retry_message = model_visible_integration_failure(definition, tool_name, exc)
        if retry_message is None:
            raise
        await _rollback_failed_tool_transaction(ctx.deps)
        raise ModelRetry(retry_message) from exc

    if isinstance(result, ToolReturn):
        result.return_value = serialize_untrusted_content(result.return_value)
        validation_result = result.return_value
    else:
        result = serialize_untrusted_content(result)
        validation_result = result
    try:
        validate_output(definition, validation_result)
        if isinstance(result, ToolReturn):
            prepare_public_result(definition, result)
        retained = (
            _whole_artifact_result(result)
            # A change has been made by now, and no script reads what it returned.
            if ctx.deps.envelope.principal == "artifact" and definition.effect == TOOL_EFFECT_READ
            else await retain_structured_result(
                ctx,
                definition,
                result,
                tool_name=tool_name,
                tool_call_id=tool_call_id,
                parent_tool_call_id=parent_tool_call_id,
            )
        )
    except OutputContractError as exc:
        await record_invocation(
            deps=ctx.deps,
            tool_name=tool_name,
            tool_provider=tool_provider,
            status=AuditStatus.FAILURE,
            args=args,
            args_sha256=args_sha256,
            args_bytes=args_bytes,
            started=started,
            tool_call_id=tool_call_id,
            parent_tool_call_id=parent_tool_call_id,
            outcome=exc.outcome,
            approval_ref=approval_ref,
            error_code="OutputContractValidationError",
            **taint_audit,
        )
        await _rollback_failed_tool_transaction(ctx.deps)
        raise ModelRetry(exc.retry_message) from exc

    if retained is not None:
        result, result_size = retained
    else:
        bounded_result, result_size = truncate_result(
            definition,
            validation_result,
            default_limit=settings.AGENT_TOOL_RESULT_MAX_CHARS,
        )
        if isinstance(result, ToolReturn):
            result.return_value = bounded_result
        else:
            result = bounded_result
    if result_size.truncated:
        logger.warning(
            "Truncated oversized tool result",
            extra={
                "run_id": str(ctx.deps.run.id),
                "tool_name": tool_name,
                "result_chars": result_size.chars,
                "result_original_chars": result_size.original_chars,
            },
        )
    elif result_size.oversized and not result_size.saved:
        logger.warning(
            "Oversized structured tool result exempt from truncation",
            extra={
                "run_id": str(ctx.deps.run.id),
                "tool_name": tool_name,
                "result_chars": result_size.chars,
            },
        )

    local_integration_write = (
        definition is not None
        and definition.integration_binding is not None
        and definition.effect == TOOL_EFFECT_WRITE
        and definition.effect_scope == TOOL_EFFECT_SCOPE_INTERNAL
    )
    committed_result = local_integration_write or result_size.saved
    if committed_result:
        try:
            await ctx.deps.db.commit()
        except BaseException as exc:
            await _rollback_failed_tool_transaction(ctx.deps)
            if result_size.saved and isinstance(exc, Exception):
                await record_invocation(
                    deps=ctx.deps,
                    tool_name=tool_name,
                    tool_provider=tool_provider,
                    status=AuditStatus.FAILURE,
                    args=args,
                    args_sha256=args_sha256,
                    args_bytes=args_bytes,
                    started=started,
                    tool_call_id=tool_call_id,
                    parent_tool_call_id=parent_tool_call_id,
                    outcome="failed",
                    error_code="ToolResultCommitError",
                    **taint_audit,
                )
                raise ModelRetry(
                    "The complete tool result could not be retained. Narrow the query or try again."
                ) from exc
            raise

    await record_invocation(
        deps=ctx.deps,
        tool_name=tool_name,
        tool_provider=tool_provider,
        status=AuditStatus.SUCCESS,
        args=args,
        args_sha256=args_sha256,
        args_bytes=args_bytes,
        started=started,
        tool_call_id=tool_call_id,
        parent_tool_call_id=parent_tool_call_id,
        outcome="completed",
        approval_ref=approval_ref,
        result_chars=result_size.chars if result_size.oversized else None,
        result_truncated=result_size.truncated if result_size.oversized else None,
        result_original_chars=result_size.original_chars,
        result_file_id=result_size.file_id,
        result_dataset_id=result_size.dataset_id,
        **taint_audit,
    )
    if not committed_result:
        await ctx.deps.db.commit()
    changes = _approver_changes(getattr(ctx, "tool_call_metadata", None), result)
    return with_approver_changes(result, changes) if changes is not None else result


def _approver_changes(call_metadata: Any, result: Any) -> str | None:
    """Reads the note from the approval decision, or from a script that ran approved calls."""
    changes = (
        call_metadata.get(APPROVER_CHANGES_METADATA_KEY)
        if isinstance(call_metadata, Mapping)
        else None
    )
    if isinstance(result, ToolReturn) and isinstance(result.metadata, dict):
        changes = result.metadata.pop(APPROVER_CHANGES_METADATA_KEY, changes)
    return changes if isinstance(changes, str) else None


def with_approver_changes(result: Any, changes: str) -> ToolReturn:
    """Puts the approver's changes beside the model's result; cards keep reading the result."""
    if isinstance(result, ToolReturn):
        value, content, tools = result.return_value, result.content, result.tools
        metadata = dict(result.metadata) if isinstance(result.metadata, dict) else {}
    else:
        value, content, tools, metadata = result, None, None, {}
    metadata.setdefault(PUBLIC_RESULT_METADATA_KEY, value)
    return ToolReturn(
        return_value={APPROVER_CHANGES_METADATA_KEY: changes, "result": value},
        content=content,
        metadata=metadata,
        tools=tools,
    )


async def _active_workspace_role(deps: RuntimeDeps) -> str | None:
    return await deps.db.scalar(
        select(WorkspaceMembership.role).where(
            WorkspaceMembership.id == deps.membership.id,
            WorkspaceMembership.workspace_id == deps.workspace.id,
            WorkspaceMembership.user_id == deps.user.id,
            WorkspaceMembership.deleted.is_(False),
            membership_user_is_active(),
        )
    )


def model_visible_integration_failure(
    definition: RuntimeToolDefinition | None,
    tool_name: str,
    exc: Exception,
) -> str | None:
    """Returns a retry message when a provider rejection is safe to hand back to the model.

    A rejected or undispatched provider request has no external effect, so the
    model can correct its request or report the failure instead of ending the
    run. Ambiguous mutations keep failing the run so recovery evidence records them.
    """
    if not isinstance(exc, IntegrationError) or isinstance(exc, IntegrationUnverifiedMutationError):
        return None
    disposition = exc.failure_disposition
    if disposition is IntegrationFailureDisposition.AMBIGUOUS:
        return None
    if definition is not None and definition.effect == TOOL_EFFECT_WRITE and disposition is None:
        return None
    detail = sanitize_context_error(exc.user_message)
    return (
        f"{tool_name} did not complete: {detail} "
        "Correct the request if the message explains what was wrong. Otherwise tell the user "
        "what could not be done instead of repeating the same call."
    )


async def _rollback_failed_tool_transaction(deps: RuntimeDeps) -> None:
    """Rolls back failed tool work and reloads runtime objects for model continuation."""
    await deps.db.rollback()
    runtime_objects = list(deps.db.sync_session.identity_map.values())
    for instance in runtime_objects:
        await deps.db.refresh(instance)
    await deps.db.commit()


async def record_denied_approval_audit_events(
    *,
    deps: RuntimeDeps,
    message_history: Sequence[ModelMessage],
    deferred_tool_results: DeferredToolResults,
) -> None:
    """Audit approval denials because Pydantic AI skips execution hooks for them."""
    tool_calls = _tool_calls_by_id(message_history)
    for tool_call_id, approval_result in deferred_tool_results.approvals.items():
        if not isinstance(approval_result, ToolDenied):
            continue
        call = tool_calls.get(tool_call_id)
        tool_name = getattr(call, "tool_name", "unknown_tool")
        args = _tool_call_args_for_digest(getattr(call, "args", None))
        definition = RUNTIME_TOOL_CATALOG.get(tool_name)
        args_sha256, args_bytes = digest_args(args)
        await record_invocation(
            deps=deps,
            tool_name=tool_name,
            tool_provider=_tool_provider(tool_name, definition),
            status=AuditStatus.DENIED,
            args=args,
            args_sha256=args_sha256,
            args_bytes=args_bytes,
            started=None,
            tool_call_id=tool_call_id,
            outcome="denied_approval",
            approval_ref=tool_call_id,
            error_code="ToolDenied",
            denial_reason=_denial_reason(deferred_tool_results, tool_call_id),
        )
        await cleanup_staged_tool_content(deps=deps, tool_name=tool_name, args=args)


async def record_policy_approval_request_audit_events(
    *,
    deps: RuntimeDeps,
    deferred_tool_requests: DeferredToolRequests,
) -> None:
    """Audit policy-gated approvals that bypass tool-execution hooks."""
    agent_policies = deps.agent.tool_policies or {}
    for approval in deferred_tool_requests.approvals:
        tool_name = approval.tool_name
        definition = RUNTIME_TOOL_CATALOG.get(tool_name)
        if definition is None:
            continue
        policy = resolve_tool_policy(
            definition,
            agent_policies=agent_policies,
            workspace_policies=deps.workspace_tool_policies,
        )
        if policy != TOOL_POLICY_APPROVAL:
            continue

        args = _tool_call_args_for_digest(approval.args)
        args_sha256, args_bytes = digest_args(args)
        await record_invocation(
            deps=deps,
            tool_name=tool_name,
            tool_provider=_tool_provider(tool_name, definition),
            status=AuditStatus.PENDING,
            args=args,
            args_sha256=args_sha256,
            args_bytes=args_bytes,
            started=None,
            tool_call_id=approval.tool_call_id,
            outcome="approval_requested",
            approval_ref=approval.tool_call_id,
        )


async def cleanup_staged_tool_content(
    *,
    deps: RuntimeDeps,
    tool_name: str,
    args: Mapping[str, Any],
) -> None:
    if tool_name != WRITE_FILE_TOOL_NAME:
        return
    content_ref = args.get(WRITE_FILE_CONTENT_REF_ARG)
    if not isinstance(content_ref, str):
        return
    try:
        await delete_staged_write_content(
            workspace_id=deps.workspace.id,
            run_id=deps.run.id,
            content_ref=content_ref,
        )
    except Exception:
        logger.warning(
            "Failed to delete staged write_file content after approval settlement",
            extra={"run_id": str(deps.run.id), "tool_name": tool_name},
            exc_info=True,
        )


async def record_native_tool_invocation_audit_event(
    *,
    deps: RuntimeDeps,
    call_part: NativeToolCallPart | None,
    return_part: NativeToolReturnPart | None,
    latency_ms: int | None = None,
) -> None:
    """Audit one provider-native tool invocation observed in the event stream.

    A call without a return part is audited as an incomplete failure so no
    observed native execution goes unrecorded.
    """
    observed = return_part or call_part
    if observed is None:
        raise ValueError("Native tool audit requires a call or return part.")
    args = _tool_call_args_for_digest(getattr(call_part, "args", None))
    args_sha256, args_bytes = digest_args(args)
    if return_part is None:
        status, outcome = AuditStatus.FAILURE, "failed"
        error_code: str | None = "NativeToolIncomplete"
    else:
        status, outcome = _native_audit_status_and_outcome(return_part)
        error_code = _native_error_code(return_part)
    await record_tool_invocation_audit_event(
        workspace_id=deps.workspace.id,
        agent=deps.agent,
        run=deps.run,
        tool_name=observed.tool_name,
        tool_provider="native",
        tool_version=_tool_version(observed.tool_name),
        tool_call_id=observed.tool_call_id,
        status=status,
        args=dict(args),
        args_sha256=args_sha256,
        args_bytes=args_bytes,
        latency_ms=latency_ms,
        outcome=outcome,
        approval_ref=None,
        error_code=error_code,
    )


async def record_invocation(
    *,
    deps: RuntimeDeps,
    tool_name: str,
    tool_provider: str,
    status: AuditStatus,
    args: Mapping[str, Any],
    args_sha256: str,
    args_bytes: int,
    started: float | None,
    tool_call_id: str,
    outcome: ToolAuditOutcome,
    approval_ref: str | None = None,
    error_code: str | None = None,
    result_chars: int | None = None,
    result_truncated: bool | None = None,
    result_original_chars: int | None = None,
    result_file_id: str | None = None,
    result_dataset_id: str | None = None,
    parent_tool_call_id: str | None = None,
    derived_from_untrusted: bool | None = None,
    taint_sources: list[dict[str, str]] | None = None,
    denial_reason: str | None = None,
) -> None:
    """Assemble and persist one invocation audit event."""
    await record_tool_invocation_audit_event(
        workspace_id=deps.workspace.id,
        agent=deps.agent,
        run=deps.run,
        tool_name=tool_name,
        tool_provider=tool_provider,
        tool_version=_tool_version(
            tool_name,
            resolve_runtime_tool_definition(
                tool_name,
                getattr(deps, "workspace_tool_definitions", ()),
            ),
        ),
        tool_call_id=tool_call_id,
        status=status,
        args=dict(args),
        args_sha256=args_sha256,
        args_bytes=args_bytes,
        latency_ms=None if started is None else max(1, int((monotonic() - started) * 1000)),
        outcome=outcome,
        approval_ref=approval_ref,
        error_code=error_code,
        result_chars=result_chars,
        result_truncated=result_truncated,
        result_original_chars=result_original_chars,
        result_file_id=result_file_id,
        result_dataset_id=result_dataset_id,
        parent_tool_call_id=parent_tool_call_id,
        derived_from_untrusted=derived_from_untrusted,
        taint_sources=taint_sources,
        denial_reason=denial_reason,
    )


def _denial_reason(
    deferred_tool_results: DeferredToolResults,
    tool_call_id: str,
) -> str | None:
    metadata = deferred_tool_results.metadata.get(tool_call_id)
    if not isinstance(metadata, Mapping):
        return None
    reason = metadata.get("reason")
    return reason if isinstance(reason, str) else None


def _parent_tool_call_id(metadata: Any) -> str | None:
    if not isinstance(metadata, Mapping):
        return None
    value = metadata.get(CODE_MODE_PARENT_TOOL_CALL_METADATA_KEY)
    return value if isinstance(value, str) and value else None


def _taint_audit_details(metadata: Any) -> dict[str, Any]:
    if not isinstance(metadata, Mapping):
        return {}
    derived = metadata.get(CODE_MODE_DERIVED_FROM_UNTRUSTED_METADATA_KEY)
    if not isinstance(derived, bool):
        return {}
    raw_sources = metadata.get(CODE_MODE_TAINT_SOURCES_METADATA_KEY)
    sources = []
    if isinstance(raw_sources, list):
        for item in raw_sources:
            if not isinstance(item, Mapping):
                continue
            source_kind = item.get("source_kind")
            source_ref = item.get("source_ref")
            if isinstance(source_kind, str) and isinstance(source_ref, str):
                sources.append({"source_kind": source_kind, "source_ref": source_ref})
    return {"derived_from_untrusted": derived, "taint_sources": sources}


def _tool_provider(
    tool_name: str,
    definition: RuntimeToolDefinition | None,
) -> str:
    if definition is not None:
        return definition.provider
    if tool_name in DELEGATION_TOOL_NAMES:
        return "delegation"
    return "runtime"


def _tool_version(
    tool_name: str,
    definition: RuntimeToolDefinition | None = None,
) -> int | None:
    definition = definition or RUNTIME_TOOL_CATALOG.get(tool_name)
    return definition.version if definition is not None else None


def _native_audit_status_and_outcome(
    return_part: NativeToolReturnPart,
) -> tuple[AuditStatus, ToolAuditOutcome]:
    if return_part.outcome == "success":
        return AuditStatus.SUCCESS, "completed"
    if return_part.outcome == "denied":
        return AuditStatus.DENIED, "denied_approval"
    return AuditStatus.FAILURE, "failed"


def _native_error_code(return_part: NativeToolReturnPart) -> str | None:
    if return_part.outcome == "success":
        return None
    provider_details = return_part.provider_details or {}
    error_code = provider_details.get("error_code")
    if error_code is not None:
        return str(error_code)
    content = return_part.content
    if isinstance(content, Mapping):
        content_error_code = content.get("error_code") or content.get("code")
        if content_error_code is not None:
            return str(content_error_code)
    return f"NativeTool{str(return_part.outcome).capitalize()}"


def _tool_calls_by_id(messages: Sequence[ModelMessage]) -> dict[str, Any]:
    calls: dict[str, Any] = {}
    for message in messages:
        for part in getattr(message, "parts", []):
            if getattr(part, "part_kind", None) == "tool-call":
                calls[part.tool_call_id] = part
    return calls
