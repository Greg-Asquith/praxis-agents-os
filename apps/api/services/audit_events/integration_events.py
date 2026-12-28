# apps/api/services/audit_events/integration_events.py

"""Committed per-resource audit records for integration operations."""

import logging
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_async_db_session_factory, set_session_tenant_context
from models.agent import Agent
from models.agent_run import AgentRun
from models.audit_event import AuditEvent
from models.user import User
from services.audit_events.enums import (
    AuditAction,
    AuditActorType,
    AuditResourceType,
    AuditStatus,
)
from services.audit_events.integration_operation_detail import (
    IntegrationOperationCheckpoint,
    IntegrationOperationDetail,
)
from utils.json_safe import json_safe_details

logger = logging.getLogger(__name__)


async def record_integration_operation_audit_event(
    *,
    workspace_id: UUID,
    agent: Agent,
    run: AgentRun,
    tool_call_id: str | None,
    tool_name: str,
    provider_key: str,
    connection_id: UUID,
    integration_resource_id: UUID,
    external_id: str,
    operation: str,
    status: AuditStatus,
    external_ref: str | None,
    error_code: str | None,
    operation_detail: IntegrationOperationDetail | None = None,
    checkpoints: Sequence[IntegrationOperationCheckpoint] = (),
    related_event_id: UUID | None = None,
    latency_ms: int | None = None,
    http_requests: int | None = None,
    http_attempts: int | None = None,
    raise_on_error: bool = False,
    db: AsyncSession | None = None,
) -> UUID | None:
    """Records provider evidence independently or in the local mutation transaction.

    Strict callers receive persistence errors so external writes cannot silently
    outlive the durable evidence promised to operators.
    """
    try:
        details = {
            "run_id": str(run.id),
            "tool_call_id": tool_call_id,
            "connection_id": str(connection_id),
            "integration_resource_id": str(integration_resource_id),
            "external_id": external_id,
            "provider_operation": operation,
            "external_ref": external_ref,
            "error_code": error_code,
            "related_event_id": str(related_event_id) if related_event_id else None,
            **({"latency_ms": latency_ms} if latency_ms is not None else {}),
            **({"http_requests": http_requests} if http_requests is not None else {}),
            **({"http_attempts": http_attempts} if http_attempts is not None else {}),
        }
        if operation_detail is not None:
            details["operation_detail"] = operation_detail.model_dump(mode="json")
        if checkpoints:
            details["checkpoints"] = [item.model_dump(mode="json") for item in checkpoints]
        event = AuditEvent(
            workspace_id=workspace_id,
            action=AuditAction.EXECUTE,
            resource_type=AuditResourceType.INTEGRATION_RESOURCE,
            resource_id=str(integration_resource_id),
            status=status,
            summary=(
                f"Agent {agent.name or agent.id} ran {operation} on "
                f"{provider_key} resource {external_id}: {status}"
            ),
            tool_name=tool_name,
            tool_provider=provider_key,
            actor_type=AuditActorType.AGENT,
            actor_id=str(agent.id),
            actor_display=agent.name,
            requested_by_user_id=run.user_id,
            details=json_safe_details(details),
        )
        if db is not None:
            db.add(event)
            await db.flush()
            return event.id
        return await _commit_event(event, workspace_id=workspace_id, user_id=run.user_id)
    except Exception:
        logger.warning("Failed to record integration operation audit event", exc_info=True)
        if raise_on_error or db is not None:
            raise
        return None


async def record_account_read_audit_event(
    *,
    workspace_id: UUID,
    user: User,
    agent_id: UUID,
    artifact_id: UUID | None,
    version_id: UUID | None,
    source_key: str,
    tool_name: str,
    provider_key: str,
    connection_id: UUID,
    integration_resource_id: UUID,
    external_id: str,
    operation: str,
    status: AuditStatus,
    error_code: str | None,
    latency_ms: int | None = None,
    http_requests: int | None = None,
    http_attempts: int | None = None,
) -> UUID | None:
    """Records one read that a widget or an Artifact made for a person, with no agent run."""
    details = {
        "agent_id": str(agent_id),
        "artifact_id": str(artifact_id) if artifact_id else None,
        "version_id": str(version_id) if version_id else None,
        "source_key": source_key,
        "connection_id": str(connection_id),
        "integration_resource_id": str(integration_resource_id),
        "external_id": external_id,
        "provider_operation": operation,
        "error_code": error_code,
        "latency_ms": latency_ms,
        "http_requests": http_requests,
        "http_attempts": http_attempts,
    }
    event = AuditEvent(
        workspace_id=workspace_id,
        action=AuditAction.READ,
        resource_type=AuditResourceType.INTEGRATION_RESOURCE,
        resource_id=str(integration_resource_id),
        status=status,
        summary=(
            f"A data source ran {operation} on {provider_key} resource {external_id} "
            f"for {user.email}: {status}"
        ),
        tool_name=tool_name,
        tool_provider=provider_key,
        actor_type=AuditActorType.USER,
        actor_id=str(user.id),
        actor_display=user.email,
        requested_by_user_id=user.id,
        details=json_safe_details(
            {key: value for key, value in details.items() if value is not None}
        ),
    )
    try:
        return await _commit_event(event, workspace_id=workspace_id, user_id=user.id)
    except Exception:
        logger.warning("Failed to record account read audit event", exc_info=True)
        return None


async def _commit_event(event: AuditEvent, *, workspace_id: UUID, user_id: UUID | None) -> UUID:
    """Saves the event in a transaction of its own, so nothing else can roll it back."""
    session_factory = get_async_db_session_factory()
    async with session_factory() as audit_db:
        await set_session_tenant_context(audit_db, workspace_id=workspace_id, user_id=user_id)
        audit_db.add(event)
        await audit_db.flush()
        event_id = event.id
        await audit_db.commit()
        return event_id
