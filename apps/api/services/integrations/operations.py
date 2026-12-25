# apps/api/services/integrations/operations.py

"""Provider-neutral audit orchestration for integration operations."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass, field
from time import monotonic
from typing import Literal
from uuid import UUID

from pydantic_ai import RunContext
from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.integration import (
    IntegrationFailureDisposition,
    IntegrationUnverifiedMutationError,
)
from models.agent import Agent
from models.agent_run import AgentRun
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import (
    TOOL_EFFECT_SCOPE_INTERNAL,
    TOOL_EFFECT_WRITE,
    TOOL_EGRESS_EXTERNAL_WRITE,
    RuntimeToolDefinition,
)
from services.audit_events import (
    AuditStatus,
    IntegrationOperationCheckpoint,
    IntegrationOperationDetail,
    PendingIntegrationOperationDetail,
    TerminalIntegrationOperationDetail,
    record_account_read_audit_event,
    record_integration_operation_audit_event,
    validate_checkpoint_bounds,
)
from services.integrations.account_reads.domain import AccountReadDeps
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.http import TransportAttemptCounter, track_transport_attempts
from services.integrations.utils import (
    integration_exception_evidence,
    integration_failure_code,
    validate_integration_audit_input,
    validate_integration_audit_outcome,
)

type IntegrationTerminalAuditStatus = Literal[
    AuditStatus.SUCCESS,
    AuditStatus.PARTIAL,
    AuditStatus.FAILURE,
    AuditStatus.UNVERIFIED,
    AuditStatus.DENIED,
]
_TERMINAL_AUDIT_FINALIZE_TIMEOUT_SECONDS = 3.0


@dataclass(frozen=True)
class IntegrationAuditOutcome[T]:
    value: T
    status: IntegrationTerminalAuditStatus = AuditStatus.SUCCESS
    external_ref: str | None = None
    operation_detail: TerminalIntegrationOperationDetail | None = None
    unverified_result: object | None = None


@dataclass
class _CheckpointScope:
    ctx: RunContext[RuntimeDeps]
    entry: ResolvedContextEntry
    tool_name: str
    operation: str
    pending_detail: PendingIntegrationOperationDetail
    pending_event_id: UUID
    latest: dict[tuple[str, int], IntegrationOperationCheckpoint] = field(default_factory=dict)


_checkpoint_scope: ContextVar[_CheckpointScope | None] = ContextVar(
    "integration_operation_checkpoints", default=None
)


async def run_audited_integration_operation[T](
    ctx: RunContext[RuntimeDeps | AccountReadDeps],
    entry: ResolvedContextEntry,
    *,
    tool_name: str,
    operation: str,
    execute: Callable[[], Awaitable[IntegrationAuditOutcome[T]]],
    pending_operation_detail: PendingIntegrationOperationDetail | None = None,
    prepare_pending_operation: Callable[[], Awaitable[PendingIntegrationOperationDetail]]
    | None = None,
) -> T:
    """Execute one provider operation with metadata-derived audit durability."""
    definition = _resolve_integration_definition(ctx, tool_name, entry)
    durable = _is_external_write(definition)
    validate_integration_audit_input(durable, pending_operation_detail, prepare_pending_operation)

    resolved_pending_detail = pending_operation_detail
    pending_event_id = None
    scope: _CheckpointScope | None = None
    started = monotonic()
    with track_transport_attempts() as transport:
        try:
            if prepare_pending_operation is not None:
                resolved_pending_detail = await prepare_pending_operation()
            if durable and not isinstance(
                resolved_pending_detail, PendingIntegrationOperationDetail
            ):
                raise ValueError(
                    "External integration writes require pending-phase operation detail"
                )
            if durable:
                pending_event_id = await _record_operation(
                    ctx,
                    entry,
                    tool_name=tool_name,
                    operation=operation,
                    status=AuditStatus.PENDING,
                    operation_detail=resolved_pending_detail,
                    raise_on_error=True,
                )
                scope = _CheckpointScope(
                    ctx, entry, tool_name, operation, resolved_pending_detail, pending_event_id
                )
            # Always set, so a read nested in a write can't checkpoint against the write.
            token = _checkpoint_scope.set(scope)
            try:
                outcome = await execute()
            finally:
                _checkpoint_scope.reset(token)
            validate_integration_audit_outcome(outcome, durable)
        except asyncio.CancelledError as exc:
            status, exception_detail = integration_exception_evidence(
                exc, resolved_pending_detail, durable=durable, pending_event_id=pending_event_id
            )
            with suppress(BaseException):
                await _record_terminal_operation(
                    ctx,
                    entry,
                    tool_name=tool_name,
                    operation=operation,
                    status=status,
                    error_code=integration_failure_code(exc),
                    operation_detail=exception_detail,
                    checkpoints=_latest_checkpoints(scope),
                    related_event_id=pending_event_id,
                    latency_ms=_elapsed_ms(started),
                    transport=transport,
                    raise_on_error=durable,
                )
            raise
        except Exception as exc:
            status, exception_detail = integration_exception_evidence(
                exc, resolved_pending_detail, durable=durable, pending_event_id=pending_event_id
            )
            await _record_terminal_operation(
                ctx,
                entry,
                tool_name=tool_name,
                operation=operation,
                status=status,
                error_code=integration_failure_code(exc),
                operation_detail=exception_detail,
                checkpoints=_latest_checkpoints(scope),
                related_event_id=pending_event_id,
                latency_ms=_elapsed_ms(started),
                transport=transport,
                raise_on_error=durable,
            )
            raise

        await _record_terminal_operation(
            ctx,
            entry,
            tool_name=tool_name,
            operation=operation,
            db=(
                ctx.deps.db
                if definition.effect == TOOL_EFFECT_WRITE
                and definition.effect_scope == TOOL_EFFECT_SCOPE_INTERNAL
                else None
            ),
            status=outcome.status,
            external_ref=outcome.external_ref,
            operation_detail=outcome.operation_detail,
            checkpoints=_latest_checkpoints(scope),
            related_event_id=pending_event_id,
            latency_ms=_elapsed_ms(started),
            transport=transport,
            raise_on_error=durable,
        )
    if outcome.status == AuditStatus.UNVERIFIED:
        raise IntegrationUnverifiedMutationError(
            "The provider mutation outcome could not be verified exactly.",
            provider_key=entry.provider_key,
            connection_id=str(entry.connection_id),
            operation=operation,
            failure_disposition=IntegrationFailureDisposition.AMBIGUOUS,
            result_data=outcome.unverified_result,
        )
    return outcome.value


async def checkpoint_integration_operation(checkpoint: IntegrationOperationCheckpoint) -> None:
    """Records identities learned mid-write before the request that depends on them is sent.

    Raises when no external write is running or the record isn't committed, so the
    caller stops before the effect the checkpoint guards.
    """
    scope = _checkpoint_scope.get()
    if scope is None:
        raise RuntimeError("Only external integration writes can record checkpoints")
    group = next(
        (item for item in scope.pending_detail.intent_groups if item.key == checkpoint.group_key),
        None,
    )
    if group is None or checkpoint.intent_index >= len(group.items):
        raise ValueError("A checkpoint must name a requested item")
    latest = {**scope.latest, (checkpoint.group_key, checkpoint.intent_index): checkpoint}
    validate_checkpoint_bounds(list(latest.values()))
    scope.latest = latest
    await _record_operation(
        scope.ctx,
        scope.entry,
        tool_name=scope.tool_name,
        operation=scope.operation,
        status=AuditStatus.PENDING,
        checkpoints=(checkpoint,),
        related_event_id=scope.pending_event_id,
        raise_on_error=True,
    )


def _latest_checkpoints(scope: _CheckpointScope | None) -> list[IntegrationOperationCheckpoint]:
    return list(scope.latest.values()) if scope is not None else []


def _elapsed_ms(started: float) -> int:
    return max(1, int((monotonic() - started) * 1000))


async def _record_terminal_operation(
    ctx: RunContext[RuntimeDeps],
    entry: ResolvedContextEntry,
    *,
    tool_name: str,
    operation: str,
    status: IntegrationTerminalAuditStatus,
    external_ref: str | None = None,
    error_code: str | None = None,
    operation_detail: IntegrationOperationDetail | None,
    checkpoints: Sequence[IntegrationOperationCheckpoint],
    related_event_id: UUID | None,
    latency_ms: int | None = None,
    transport: TransportAttemptCounter | None = None,
    raise_on_error: bool,
    db: AsyncSession | None = None,
) -> None:
    if db is not None:
        await _record_operation(
            ctx,
            entry,
            tool_name=tool_name,
            operation=operation,
            status=status,
            external_ref=external_ref,
            error_code=error_code,
            operation_detail=operation_detail,
            checkpoints=checkpoints,
            related_event_id=related_event_id,
            latency_ms=latency_ms,
            transport=transport,
            raise_on_error=True,
            db=db,
        )
        return

    async def record() -> None:
        try:
            async with asyncio.timeout(_TERMINAL_AUDIT_FINALIZE_TIMEOUT_SECONDS):
                await _record_operation(
                    ctx,
                    entry,
                    tool_name=tool_name,
                    operation=operation,
                    status=status,
                    external_ref=external_ref,
                    error_code=error_code,
                    operation_detail=operation_detail,
                    checkpoints=checkpoints,
                    related_event_id=related_event_id,
                    latency_ms=latency_ms,
                    transport=transport,
                    raise_on_error=raise_on_error,
                )
        except TimeoutError:
            if raise_on_error:
                raise

    task = asyncio.create_task(record())
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:
        with suppress(BaseException):
            await asyncio.shield(task)
        raise


async def record_integration_write_denial(
    ctx: RunContext[RuntimeDeps], entry: ResolvedContextEntry
) -> None:
    """Record generic denial evidence for a registered integration write."""
    definition = _resolve_dispatched_integration_definition(ctx)
    await record_integration_write_denial_for_tool(
        definition,
        entry,
        workspace_id=ctx.deps.workspace.id,
        agent=ctx.deps.agent,
        run=ctx.deps.run,
        tool_call_id=getattr(ctx, "tool_call_id", None),
    )


async def record_integration_write_denial_for_tool(
    definition: RuntimeToolDefinition,
    entry: ResolvedContextEntry,
    *,
    workspace_id: UUID,
    agent: Agent,
    run: AgentRun,
    tool_call_id: str | None = None,
) -> None:
    """Records the same write denial during dispatch and approval resolution."""
    tool_name = definition.name
    _validate_definition_entry(definition, entry)
    if not _is_external_write(definition):
        raise RuntimeError("Write denial evidence requires an external-write tool")
    operation = tool_name.removeprefix(f"{entry.provider_key}_")
    await record_integration_operation_audit_event(
        workspace_id=workspace_id,
        agent=agent,
        run=run,
        tool_call_id=tool_call_id,
        tool_name=tool_name,
        provider_key=entry.provider_key,
        connection_id=entry.connection_id,
        integration_resource_id=entry.integration_resource_id,
        external_id=entry.external_id,
        operation=operation,
        status=AuditStatus.FAILURE,
        external_ref=None,
        error_code="write_not_permitted",
    )


def _resolve_integration_definition(
    ctx: RunContext[RuntimeDeps],
    tool_name: str,
    entry: ResolvedContextEntry,
) -> RuntimeToolDefinition:
    definition = _resolve_dispatched_integration_definition(
        ctx,
        expected_tool_name=tool_name,
    )
    _validate_definition_entry(definition, entry)
    return definition


def _resolve_dispatched_integration_definition(
    ctx: RunContext[RuntimeDeps],
    *,
    expected_tool_name: str | None = None,
) -> RuntimeToolDefinition:
    from services.agents.runtime.tools.registry import get_runtime_tool_definition

    tool_name = (getattr(ctx, "tool_name", None) or "").strip()
    if expected_tool_name is not None and tool_name != expected_tool_name:
        raise RuntimeError("Integration operation tool name does not match the dispatched tool")
    definition = get_runtime_tool_definition(tool_name)
    if definition is None:
        raise RuntimeError(f"Unknown integration runtime tool: {tool_name or '<missing>'}")
    if definition.integration_binding is None:
        raise RuntimeError("Dispatched runtime tool is not bound to an integration resource")
    if isinstance(ctx.deps, AccountReadDeps) and not definition.readable_without_run:
        raise RuntimeError(f"{tool_name} can't use a connected account without a run")
    return definition


def _validate_definition_entry(
    definition: RuntimeToolDefinition,
    entry: ResolvedContextEntry,
) -> None:
    binding = definition.integration_binding
    if binding is None:  # Guarded by _resolve_dispatched_integration_definition.
        raise RuntimeError("Dispatched runtime tool is not bound to an integration resource")
    if (
        definition.provider != entry.provider_key
        or entry.provider_key not in binding.provider_keys
        or entry.resource_type not in binding.resource_types
    ):
        raise RuntimeError("Integration operation does not match its registered provider binding")


def _is_external_write(definition: RuntimeToolDefinition) -> bool:
    return (
        definition.effect == TOOL_EFFECT_WRITE and definition.egress == TOOL_EGRESS_EXTERNAL_WRITE
    )


async def _record_operation(
    ctx: RunContext[RuntimeDeps],
    entry: ResolvedContextEntry,
    *,
    tool_name: str,
    operation: str,
    status: AuditStatus,
    external_ref: str | None = None,
    error_code: str | None = None,
    operation_detail: IntegrationOperationDetail | None = None,
    checkpoints: Sequence[IntegrationOperationCheckpoint] = (),
    related_event_id: UUID | None = None,
    latency_ms: int | None = None,
    transport: TransportAttemptCounter | None = None,
    raise_on_error: bool = False,
    db: AsyncSession | None = None,
) -> UUID | None:
    observed_transport = transport is not None and transport.requests > 0
    if isinstance(ctx.deps, AccountReadDeps):
        reader = ctx.deps.reader
        # The outcome's reference and detail are left out: they can repeat an argument's value.
        return await record_account_read_audit_event(
            workspace_id=reader.workspace.id,
            user=reader.user,
            agent_id=reader.agent_id,
            artifact_id=reader.artifact_id,
            version_id=reader.version_id,
            source_key=reader.source_key,
            tool_name=tool_name,
            provider_key=entry.provider_key,
            connection_id=entry.connection_id,
            integration_resource_id=entry.integration_resource_id,
            external_id=entry.external_id,
            operation=operation,
            status=status,
            error_code=error_code,
            latency_ms=latency_ms,
            http_requests=transport.requests if observed_transport else None,
            http_attempts=transport.attempts if observed_transport else None,
        )
    return await record_integration_operation_audit_event(
        workspace_id=ctx.deps.workspace.id,
        agent=ctx.deps.agent,
        run=ctx.deps.run,
        tool_call_id=getattr(ctx, "tool_call_id", None),
        tool_name=tool_name,
        provider_key=entry.provider_key,
        connection_id=entry.connection_id,
        integration_resource_id=entry.integration_resource_id,
        external_id=entry.external_id,
        operation=operation,
        status=status,
        external_ref=external_ref,
        error_code=error_code,
        operation_detail=operation_detail,
        checkpoints=checkpoints,
        related_event_id=related_event_id,
        latency_ms=latency_ms,
        http_requests=transport.requests if observed_transport else None,
        http_attempts=transport.attempts if observed_transport else None,
        raise_on_error=raise_on_error,
        **({"db": db} if db is not None else {}),
    )
