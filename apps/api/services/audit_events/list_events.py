# apps/api/services/audit_events/list_events.py

"""List workspace-scoped audit events."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from core.exceptions.general import AppValidationError
from models.workspace import Workspace
from services.audit_events.enums import (
    AuditAction,
    AuditActorKind,
    AuditResourceType,
    AuditStatus,
)
from services.audit_events.queries import AuditSearch, list_rolled_up_audit_events_page
from services.audit_events.schemas import AuditEventRead, AuditEventsListResponse


async def list_audit_events_for_workspace(
    db: AsyncSession,
    *,
    workspace: Workspace,
    limit: int,
    offset: int,
    action: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    actor_user_id: UUID | None = None,
    status: str | None = None,
    tool_name: str | None = None,
    tool_provider: str | None = None,
    occurred_after: datetime | None = None,
    occurred_before: datetime | None = None,
    search: str | None = None,
    actor_kind: str | None = None,
    system_only: bool = False,
    needs_attention: bool = False,
    hide_routine_automatic: bool = False,
) -> AuditEventsListResponse:
    """Return a paginated audit-event envelope for one workspace.

    ``system_only`` keeps platform activity and drops integration providers.
    ``needs_attention`` keeps events that failed, were denied, or are unconfirmed.
    ``hide_routine_automatic`` drops successful background upkeep by the platform.
    """
    parsed_action = _parse_enum(action, AuditAction, field="action")
    parsed_resource_type = _parse_enum(
        resource_type,
        AuditResourceType,
        field="resource_type",
    )
    parsed_status = _parse_enum(status, AuditStatus, field="status")
    parsed_actor_kind = _parse_enum(actor_kind, AuditActorKind, field="actor_kind")
    # Imported here because the runtime and integrations packages import this one.
    from services.agents.runtime.tools.registry import list_tool_presentations
    from services.agents.runtime.tools.workspace_tools import load_workspace_tool_definitions
    from services.integrations.manifest import PROVIDER_MANIFESTS

    audit_search = None
    if search and search.strip():
        needle = search.strip().casefold()
        definitions = list_tool_presentations(await load_workspace_tool_definitions(db, workspace))
        # The log shows tools and apps by display name, so the text is matched against those too.
        audit_search = AuditSearch(
            text=search.strip(),
            tool_names=frozenset(
                definition.name
                for definition in definitions
                if needle in definition.label.casefold()
            ),
            tool_providers=frozenset(
                key
                for key, manifest in PROVIDER_MANIFESTS.items()
                if needle in manifest.display_name.casefold()
            ),
        )

    rows, total = await list_rolled_up_audit_events_page(
        db,
        workspace_id=workspace.id,
        resource_type=parsed_resource_type,
        resource_id=resource_id,
        actor_user_id=actor_user_id,
        action=parsed_action,
        status=parsed_status,
        tool_name=tool_name,
        tool_provider=tool_provider,
        occurred_after=occurred_after,
        occurred_before=occurred_before,
        search=audit_search,
        actor_kind=parsed_actor_kind,
        excluded_tool_providers=frozenset(PROVIDER_MANIFESTS) if system_only else None,
        needs_attention=needs_attention,
        hide_routine_automatic=hide_routine_automatic,
        limit=limit,
        offset=offset,
    )

    return AuditEventsListResponse(
        events=[
            AuditEventRead.from_event(event).model_copy(
                update={
                    "detail_event_id": detail_event_id,
                    "status": effective_status,
                    "summary": effective_summary,
                }
            )
            for event, detail_event_id, effective_status, effective_summary in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def _parse_enum[T: StrEnum](
    value: str | None,
    enum_type: type[T],
    *,
    field: str,
) -> T | None:
    if value is None:
        return None
    try:
        return enum_type(value)
    except ValueError as exc:
        raise AppValidationError(
            f"Invalid {field}",
            field=field,
            details={"allowed_values": [item.value for item in enum_type]},
        ) from exc
