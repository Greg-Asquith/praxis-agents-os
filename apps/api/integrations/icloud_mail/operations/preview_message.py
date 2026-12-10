# apps/api/integrations/icloud_mail/operations/preview_message.py

"""Fetch one iCloud Mail message for the engine-owned preview sanitiser."""

from core.exceptions.integration import IntegrationValidationError
from services.integrations.plugin import IntegrationPreviewPayload, IntegrationPreviewRequest

from ..client import PROVIDER_KEY
from ..references import parse_message_key
from ..tools.utils import client_for_connection
from .read_message import fetch_message, message_bodies
from .utils import addresses, header_text

PREVIEW_OPERATION = "preview_message"


async def fetch_message_preview(
    db, connection, request: IntegrationPreviewRequest
) -> IntegrationPreviewPayload:
    key = parse_message_key(request.ref)
    if key is None:
        raise IntegrationValidationError(
            "The preview reference is invalid for this provider",
            provider_key=PROVIDER_KEY,
            operation=PREVIEW_OPERATION,
        )
    folder, uidvalidity, uid = key
    client = await client_for_connection(
        db,
        connection_id=connection.id,
        actor=request.actor,
        workspace=request.workspace,
        login_form=request.scope.permissions_metadata.get("login_form") if request.scope else None,
    )
    fetched = await client.run(
        PREVIEW_OPERATION,
        lambda session: fetch_message(session, folder, uidvalidity, uid, PREVIEW_OPERATION),
    )
    message = fetched.message
    plain, html = message_bodies(message)
    meta: dict[str, object] = {
        "subject": header_text(message, "subject"),
        "date": header_text(message, "date"),
        "folder": folder,
    }
    for name in ("from", "to", "cc"):
        meta[name] = ", ".join(item["address"] for item in addresses(message, name))
    return IntegrationPreviewPayload(
        content_type="html" if html is not None else "text",
        content=html if html is not None else (plain or ""),
        meta=meta,
    )
