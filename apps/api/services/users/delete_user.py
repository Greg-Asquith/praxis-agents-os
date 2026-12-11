# apps/api/services/users/delete_user.py

"""Delete a user through super-admin user management."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.auth.sessions import session_manager
from core.database import tenant_context
from core.exceptions.general import AppValidationError
from models.integrations import ExternalCredential
from models.user import User, UserAuth
from models.workspace import WorkspaceMembership
from services.agent_schedules.disable_user_schedules import disable_user_schedules
from services.audit_events import AuditAction, record_user_audit_event
from services.integrations.credentials import revoke_credential
from services.mail_merge import stop_user_mail_merges
from services.users.utils import get_user_or_raise


async def delete_user(
    db: AsyncSession,
    *,
    request: Request,
    actor: User,
    user_id: UUID,
) -> None:
    if actor.id == user_id:
        raise AppValidationError("You cannot delete your own user account", field="user_id")

    user = await get_user_or_raise(db, user_id=user_id)
    user.soft_delete(deleted_by=actor.id, cascade=False)
    await session_manager.revoke_user_sessions(db, user_id=str(user.id))
    disabled_schedules = await disable_user_schedules(
        db, request=request, actor=actor, user_id=user.id, reason="user_deleted"
    )
    stopped_mail_merges = await stop_user_mail_merges(
        db, request=request, actor=actor, user_id=user.id, reason="user_deleted"
    )
    revoked_credentials = await _revoke_personal_credentials(db, user_id=user.id)
    # Explicit async updates: the ORM cascade would lazy-load relationships.
    soft_deleted = {"deleted": True, "deleted_at": datetime.now(UTC), "deleted_by": actor.id}
    for model in (WorkspaceMembership, UserAuth):
        await db.execute(
            update(model)
            .where(model.user_id == user.id, model.deleted.is_(False))
            .values(**soft_deleted)
        )
    await db.flush()
    await record_user_audit_event(
        db,
        action=AuditAction.DELETE,
        user=user,
        actor=actor,
        request=request,
        details={
            "source": "admin",
            "disabled_schedules": disabled_schedules,
            "stopped_mail_merges": stopped_mail_merges,
            "revoked_credentials": revoked_credentials,
        },
    )


async def _revoke_personal_credentials(db: AsyncSession, *, user_id: UUID) -> int:
    """Revoke the user's personal connections and remove their stored secrets."""
    # Personal rows are visible only under the owner's user context.
    async with tenant_context(db, user_id=user_id):
        credential_ids = (
            await db.scalars(
                select(ExternalCredential.id).where(
                    ExternalCredential.owner_user_id == user_id,
                    ExternalCredential.deleted.is_(False),
                    ExternalCredential.revoked_at.is_(None),
                )
            )
        ).all()
        for credential_id in credential_ids:
            await revoke_credential(
                db, credential_id=credential_id, connection_audit_action=AuditAction.DELETE
            )
    return len(credential_ids)
