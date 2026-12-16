# apps/api/integrations/outlook_mail/shared_mailbox.py

"""Verifies delegated Inbox access and confines reads to the selected mailbox."""

from urllib.parse import quote

from email_validator import EmailNotValidError, validate_email

from core.exceptions.integration import (
    IntegrationNotFoundError,
    IntegrationPermissionError,
    IntegrationValidationError,
)
from services.integrations.http import IntegrationRequestPolicy
from services.integrations.microsoft_graph import (
    MicrosoftGraphClient,
    graph_client_for_connection,
    graph_string,
)
from services.integrations.plugin import ReadOnlyResourceLookup

SHARED_MAILBOX = "outlook_shared_mailbox"


def _mailbox_root(address: str) -> str:
    try:
        validate_email(address, check_deliverability=False, allow_smtputf8=False)
        if any(char in address for char in "/%?#"):
            raise EmailNotValidError()
    except EmailNotValidError:
        raise IntegrationValidationError(
            "Enter the shared mailbox's Microsoft sign-in address.",
            provider_key="outlook_mail",
            operation="verify_shared_mailbox",
        ) from None
    return f"/users/{quote(address, safe='')}"


async def verify_shared_mailbox(db, connection, address: str) -> str:
    """Checks the signed-in person's access without retrieving any message content."""
    address = address.strip().lower()
    root = _mailbox_root(address)
    client = graph_client_for_connection(db, connection, expected_provider_key="outlook_mail")
    profile = await client.get(
        "/me",
        operation="verify_shared_mailbox",
        policy=IntegrationRequestPolicy.READ,
        params={"$select": "mail,userPrincipalName"},
    )
    own_addresses = {graph_string(profile, key).lower() for key in ("mail", "userPrincipalName")}
    if not any(own_addresses) or address in own_addresses:
        raise IntegrationValidationError(
            "Select your own mailbox in the list. Enter a different address for a shared mailbox.",
            provider_key="outlook_mail",
            operation="verify_shared_mailbox",
        )
    try:
        inbox = await client.get(
            f"{root}/mailFolders/inbox",
            operation="verify_shared_mailbox",
            policy=IntegrationRequestPolicy.READ,
            params={"$select": "id"},
        )
    except (IntegrationPermissionError, IntegrationNotFoundError, IntegrationValidationError):
        raise IntegrationValidationError(
            "Outlook couldn't open that Inbox. Check the Microsoft sign-in address and your mailbox access.",
            provider_key="outlook_mail",
            operation="verify_shared_mailbox",
        ) from None
    if not graph_string(inbox, "id"):
        raise IntegrationValidationError(
            "Outlook didn't confirm access to the Inbox.",
            provider_key="outlook_mail",
            operation="verify_shared_mailbox",
        )
    return address


SHARED_MAILBOX_LOOKUP = ReadOnlyResourceLookup(
    resource_type=SHARED_MAILBOX, required_scope="Mail.Read.Shared", verify=verify_shared_mailbox
)


class SharedMailboxClient:
    """Routes only mail reads through the address verified for this context entry."""

    def __init__(self, client: MicrosoftGraphClient, address: str) -> None:
        self._client = client
        self._root = _mailbox_root(address)

    def _path(self, path: str) -> str:
        parts = path.split("/")
        if (
            parts[:2] != ["", "me"]
            or len(parts) < 3
            or parts[2] not in {"mailFolders", "messages"}
            or any(part in {".", ".."} for part in parts)
        ):
            raise IntegrationValidationError(
                "This operation is unavailable for a shared mailbox.",
                provider_key="outlook_mail",
                operation="read_shared_mailbox",
            )
        return self._root + path.removeprefix("/me")

    async def get(self, path: str, **kwargs):
        return await self._client.get(self._path(path), **kwargs)

    async def paginate(self, path: str, **kwargs):
        return await self._client.paginate(self._path(path), **kwargs)

    async def get_graph_bytes(self, path: str, **kwargs) -> bytes:
        return await self._client.get_graph_bytes(self._path(path), **kwargs)
