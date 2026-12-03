# apps/api/core/cloud_identity/gcp_metadata.py

"""Google ID tokens for the service account this process runs as."""

import asyncio

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2 import id_token

GCP_ID_TOKEN_TIMEOUT_SECONDS = 2.0


class GcpIdTokenUnavailableError(Exception):
    """Raised when Google doesn't issue an ID token. Its message carries no token text."""


async def fetch_gcp_id_token(audience: str) -> str:
    """Returns a fresh Google ID token for the process's service account.

    On Cloud Run the token comes from the metadata server. Each call fetches a
    token; nothing is cached.

    Args:
        audience: The audience the receiving service checks the token against.

    Raises:
        GcpIdTokenUnavailableError: If Google gives no token within two seconds.
    """
    try:
        async with asyncio.timeout(GCP_ID_TOKEN_TIMEOUT_SECONDS):
            return await asyncio.to_thread(id_token.fetch_id_token, Request(), audience)
    except (GoogleAuthError, TimeoutError) as exc:
        raise GcpIdTokenUnavailableError("Google didn't issue an ID token") from exc
