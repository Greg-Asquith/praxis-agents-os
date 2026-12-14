# apps/api/integrations/google_drive/operations/create_file.py

"""Creates a Google Doc, Sheet, Slides deck, folder, or upload on Drive's `create_file`."""

import base64
import hashlib
from typing import Any, Literal

from core.exceptions.integration import IntegrationError, IntegrationFailureDisposition
from services.integrations.http import IntegrationRequestPolicy
from services.integrations.mcp import (
    McpClient,
    VendorConfirmationAnswer,
    VendorConfirmationRequiredError,
)

from ..client import PROVIDER_KEY, call_drive_tool
from .utils import GOOGLE_FOLDER_TYPE, file_item

type NewFileKind = Literal["document", "spreadsheet", "presentation", "folder", "upload"]

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
GOOGLE_TYPES: dict[str, str] = {
    "document": "application/vnd.google-apps.document",
    "spreadsheet": "application/vnd.google-apps.spreadsheet",
    "presentation": "application/vnd.google-apps.presentation",
    "folder": GOOGLE_FOLDER_TYPE,
}
# Google converts uploaded text of these types into the kind's own Google type.
TEXT_TYPES: dict[str, str] = {"document": "text/plain", "spreadsheet": "text/csv"}
_UPLOAD_KEY = "base64Content"


def create_arguments(
    *,
    title: str,
    kind: NewFileKind,
    parent_id: str | None,
    text: str | None = None,
    upload: tuple[bytes, str] | None = None,
) -> dict[str, Any]:
    """Builds `create_file` arguments, never the deprecated `content` or `mimeType`."""
    arguments: dict[str, Any] = {"title": title}
    if parent_id is not None:
        arguments["parentId"] = parent_id
    if upload is not None:
        content, content_type = upload
        arguments["base64Content"] = base64.b64encode(content).decode("ascii")
        arguments["contentMimeType"] = content_type
    elif text:
        arguments["textContent"] = text
        arguments["contentMimeType"] = TEXT_TYPES[kind]
    else:
        arguments["contentMimeType"] = GOOGLE_TYPES[kind]
    return arguments


async def create_file(
    client: McpClient,
    *,
    account_id: str,
    arguments: dict[str, Any],
    answer: VendorConfirmationAnswer | None,
) -> dict[str, Any]:
    """Creates the file once, with no retry, and returns it as a typed row."""
    try:
        data = await call_drive_tool(
            client,
            "create_file",
            arguments,
            operation="create_file",
            policy=IntegrationRequestPolicy.MUTATION,
            answer=_with_upload(answer, arguments),
        )
    except VendorConfirmationRequiredError as exc:
        # The saved form outlives the run, so it keeps the upload's digest, not its bytes.
        exc.arguments = _held(exc.arguments)
        raise
    return file_item(data, account_id=account_id, operation="create_file")


def _held(arguments: dict[str, Any]) -> dict[str, Any]:
    content = arguments.get(_UPLOAD_KEY)
    if content is None:
        return arguments
    digest = hashlib.sha256(content.encode("ascii")).hexdigest()
    return {**arguments, _UPLOAD_KEY: f"sha256:{digest}"}


def _with_upload(
    answer: VendorConfirmationAnswer | None, arguments: dict[str, Any]
) -> VendorConfirmationAnswer | None:
    """Puts the upload back into the saved arguments once it is the content Google asked about."""
    if answer is None or _UPLOAD_KEY not in answer.state.arguments:
        return answer
    if _held(arguments) != answer.state.arguments:
        raise IntegrationError(
            "The File changed after Google asked. Ask for the upload again.",
            provider_key=PROVIDER_KEY,
            operation="create_file",
            failure_disposition=IntegrationFailureDisposition.NOT_DISPATCHED,
            error_code="vendor_confirmation_stale",
        )
    state = answer.state.model_copy(update={"arguments": arguments})
    return answer.model_copy(update={"state": state})
