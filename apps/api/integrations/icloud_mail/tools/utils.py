# apps/api/integrations/icloud_mail/tools/utils.py

"""Shared iCloud Mail tool binding and credential access."""

from uuid import UUID

from pydantic_ai import RunContext

from core.exceptions.integration import IntegrationAuthError
from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import IntegrationToolBinding, ToolFieldPresentation
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.credentials import resolve_personal_password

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
    secret = await resolve_personal_password(
        db, connection_id=connection_id, actor=actor, workspace=workspace
    )
    if secret is None:
        raise _reconnect_error(connection_id)
    return ICloudMailClient(
        account=secret.account,
        password=secret.password,
        login_form=login_form if login_form in {"name", "address"} else None,
        connection_id=str(connection_id),
        on_rejected=secret.mark_rejected,
    )


def _reconnect_error(connection_id: UUID) -> IntegrationAuthError:
    return IntegrationAuthError(
        RECONNECT_MESSAGE,
        provider_key=PROVIDER_KEY,
        connection_id=str(connection_id),
        operation="resolve_credential",
        error_code="reconnect_required",
    )
