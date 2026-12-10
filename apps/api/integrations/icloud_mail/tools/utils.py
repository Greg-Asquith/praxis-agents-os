# apps/api/integrations/icloud_mail/tools/utils.py

"""Shared iCloud Mail tool binding and credential access."""

from uuid import UUID

from pydantic_ai import RunContext

from core.exceptions.integration import IntegrationAuthError
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import IntegrationToolBinding, ToolFieldPresentation
from services.integrations.connections import mark_credential_rejected
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.credentials import get_usable_connection_credential
from services.secrets import resolve_secret
from services.secrets.domain import SecretReference

from ..client import PROVIDER_KEY, RECONNECT_MESSAGE, ICloudMailClient

ICLOUD_MAIL_BINDING = IntegrationToolBinding(
    provider_keys=frozenset({PROVIDER_KEY}),
    resource_types=frozenset({"icloud_mailbox"}),
)
RESULTS_FIELD = (ToolFieldPresentation(key="results", label="Mailboxes", format="list"),)


async def icloud_mail_client(
    ctx: RunContext[RuntimeDeps], entry: ResolvedContextEntry
) -> ICloudMailClient:
    return await client_for_connection(
        ctx.deps.db,
        connection_id=entry.connection_id,
        actor=ctx.deps.user,
        workspace=ctx.deps.workspace,
        login_form=entry.permissions_metadata.get("login_form"),
    )


async def client_for_connection(
    db, *, connection_id: UUID, actor, workspace, login_form: object = None
) -> ICloudMailClient:
    """Resolves the owner's app-specific password; a refusal asks them to replace it."""
    try:
        credential = await get_usable_connection_credential(
            db, connection_id=connection_id, actor=actor, workspace=workspace
        )
    except IntegrationAuthError as exc:
        raise _reconnect_error(connection_id) from exc
    if credential.auth_mode != "api_key" or not credential.external_principal_label:
        raise _reconnect_error(connection_id)
    password = await resolve_secret(
        db,
        SecretReference(
            provider=credential.secret_provider or "",
            name=credential.secret_name or "",
            version=credential.secret_version or "",
        ),
        workspace_id=workspace.id,
        actor_id=actor.id,
    )

    async def on_rejected() -> None:
        await mark_credential_rejected(
            db,
            connection_id=connection_id,
            credential_id=credential.id,
            audit_workspace_id=workspace.id,
        )

    return ICloudMailClient(
        account=credential.external_principal_label,
        password=password,
        login_form=login_form if login_form in {"name", "address"} else None,
        connection_id=str(connection_id),
        on_rejected=on_rejected,
    )


def _reconnect_error(connection_id: UUID) -> IntegrationAuthError:
    return IntegrationAuthError(
        RECONNECT_MESSAGE,
        provider_key=PROVIDER_KEY,
        connection_id=str(connection_id),
        operation="resolve_credential",
        error_code="reconnect_required",
    )
