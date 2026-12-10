# apps/api/integrations/gmail/operations/send_message.py

"""Send one rich HTML Gmail message with a derived plain-text alternative."""

import base64
from email.message import EmailMessage
from typing import Any

from integrations.gmail.client import GmailClient
from services.integrations.http import IntegrationRequestPolicy
from services.integrations.outgoing_email import set_html_body


def build_raw_message(
    *,
    to: list[str],
    subject: str,
    body_html: str,
    cc: list[str] | None = None,
    bcc: list[str] | None = None,
) -> str:
    """Returns the base64url MIME message, with HTML and a derived plain-text part."""
    message = EmailMessage()
    message["To"] = ", ".join(to)
    if cc:
        message["Cc"] = ", ".join(cc)
    if bcc:
        message["Bcc"] = ", ".join(bcc)
    message["Subject"] = subject
    set_html_body(message, body_html)
    return base64.urlsafe_b64encode(message.as_bytes()).decode("ascii").rstrip("=")


async def send_message(
    client: GmailClient,
    *,
    to: list[str],
    subject: str,
    body_html: str,
    cc: list[str] | None = None,
    bcc: list[str] | None = None,
) -> dict[str, Any]:
    raw = build_raw_message(to=to, subject=subject, body_html=body_html, cc=cc, bcc=bcc)
    payload = await client.post(
        "users/me/messages/send",
        operation="send_message",
        policy=IntegrationRequestPolicy.MUTATION,
        json={"raw": raw},
    )
    return {"message_id": str(payload.get("id", ""))}
