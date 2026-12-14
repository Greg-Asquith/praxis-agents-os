# apps/api/integrations/google_drive/operations/download_image.py

"""Downloads an image file's bytes so the agent can look at it."""

import base64
import binascii

from core.exceptions.integration import IntegrationDownloadTooLargeError
from services.integrations.mcp import McpClient

from ..client import call_drive_tool
from .utils import invalid_reply, payload_object

# The largest image the model providers take in one request.
MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = frozenset({"image/png", "image/jpeg"})


async def download_image(client: McpClient, *, file_id: str) -> tuple[bytes, str] | None:
    """Returns the image and its type, or None when it's over the size limit."""
    try:
        data = await call_drive_tool(
            client, "download_file_content", {"fileId": file_id}, operation="download_image"
        )
    except IntegrationDownloadTooLargeError:
        return None
    payload = payload_object(data, operation="download_image")
    content, mime_type = payload.get("content"), payload.get("mimeType")
    if not isinstance(content, str) or mime_type not in IMAGE_TYPES:
        raise invalid_reply("download_image")
    try:
        image = base64.b64decode(content, validate=True)
    except binascii.Error:
        raise invalid_reply("download_image") from None
    return (image, mime_type) if len(image) <= MAX_IMAGE_BYTES else None
