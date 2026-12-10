# apps/api/integrations/icloud_mail/tools/utils.py

"""Shared iCloud Mail tool binding and credential access."""

from typing import Any
from uuid import UUID

from pydantic_ai import RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import IntegrationToolBinding, ToolFieldPresentation
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.credentials import resolve_personal_password

from ..client import PROVIDER_KEY, RECONNECT_MESSAGE, ICloudMailClient
from ..references import ICloudMailMessageReference

ICLOUD_MAIL_BINDING = IntegrationToolBinding(
    provider_keys=frozenset({PROVIDER_KEY}),
    resource_types=frozenset({"icloud_mailbox"}),
)
RESULTS_FIELD = (ToolFieldPresentation(key="results", label="Mailboxes", format="list"),)


async def icloud_mail_client(
    ctx: RunContext[RuntimeDeps], entry: ResolvedContextEntry
) -> ICloudMailClient:
    return await client_for_entry(ctx.deps, entry)


async def client_for_entry(deps: RuntimeDeps, entry: ResolvedContextEntry) -> ICloudMailClient:
    """Returns the mailbox's client, for a tool call or for its approval display."""
    return await client_for_connection(
        deps.db,
        connection_id=entry.connection_id,
        actor=deps.user,
        workspace=deps.workspace,
        login_form=entry.permissions_metadata.get("login_form"),
    )


async def client_for_connection(
    db, *, connection_id: UUID, actor, workspace, login_form: object = None
) -> ICloudMailClient:
    """Resolves the owner's app-specific password; a refusal asks them to replace it."""
    secret = await resolve_personal_password(
        db,
        connection_id=connection_id,
        actor=actor,
        workspace=workspace,
        provider_key=PROVIDER_KEY,
        reconnect_message=RECONNECT_MESSAGE,
    )
    return ICloudMailClient(
        account=secret.account,
        password=secret.password,
        login_form=login_form if login_form in {"name", "address"} else None,
        connection_id=str(connection_id),
        on_rejected=secret.mark_rejected,
    )


def message_result(
    entry: ResolvedContextEntry, folder: str, uidvalidity: int, message: dict[str, Any]
) -> dict[str, Any]:
    # A fixed label keeps sender-controlled text out of the unframed reference.
    return {key: value for key, value in message.items() if key != "uid"} | {
        "reference": ICloudMailMessageReference(
            mailbox_id=entry.external_id,
            folder=folder,
            uidvalidity=uidvalidity,
            uid=message["uid"],
            label="iCloud Mail message",
            scope_label=entry.display_name[:500],
        )
    }
