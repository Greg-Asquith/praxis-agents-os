# apps/api/utils/isolated_service.py

"""Posts one operation to an isolated service built on the shared isolation driver."""

import asyncio
import random
import time
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, Literal

import httpx2 as httpx
from pydantic import SecretStr

from core.cloud_identity import GcpIdTokenUnavailableError, fetch_gcp_id_token

# The longest message a service sends: a dataset worker's SQL error.
MAX_MESSAGE_CHARS = 500
# Longest waits between attempts while every instance is in use.
_FIRST_RETRY_SECONDS = 0.5
_MAX_RETRY_SECONDS = 4.0

IsolatedServiceAuth = Literal["google_id_token", "shared_secret", "none"]


class IsolatedServiceError(Exception):
    """A service failure with a stable code and a message safe to show an agent."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class IsolatedService:
    """Where one isolated service listens, how to authenticate, and how to name its failures."""

    label: str
    url: str
    auth: IsolatedServiceAuth
    shared_secret: SecretStr
    error: type[IsolatedServiceError] = IsolatedServiceError


async def post_isolated_operation(
    service: IsolatedService, payload: dict[str, Any], *, request_seconds: float
) -> dict[str, Any]:
    """Returns the service's response body, raising ``service.error`` unless it reports ok.

    ``request_seconds`` covers every attempt. The code is ``busy`` when no instance took the
    request or answered in time.
    """
    try:
        response = await _post_until_taken(service, payload, request_seconds)
        body = response.json()
    except httpx.ReadTimeout as exc:
        raise _busy(service) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise service.error("unavailable", f"The {service.label} couldn't be reached.") from exc
    if not isinstance(body, dict):
        raise service.error("invalid_response", f"The {service.label} gave an invalid answer.")
    if response.status_code != 200 or body.get("ok") is not True:
        error = body.get("error") if isinstance(body.get("error"), dict) else {}
        raise service.error(
            str(error.get("code") or "failed")[:64],
            str(error.get("message") or f"The {service.label} failed.")[:MAX_MESSAGE_CHARS],
        )
    return body


async def _post_until_taken(
    service: IsolatedService, payload: dict[str, Any], request_seconds: float
) -> httpx.Response:
    """Posts again after each 429, which means no instance took the request and nothing ran.

    Retries stop once too little time is left for the operation's own ``timeout_seconds``.
    """
    deadline = time.monotonic() + request_seconds
    last_start = deadline - payload["timeout_seconds"]
    longest_wait = _FIRST_RETRY_SECONDS
    headers = await _auth_headers(service)
    async with httpx.AsyncClient() as client:
        while True:
            response = await client.post(
                f"{service.url}/v1/operations",
                json=payload,
                headers=headers,
                timeout=deadline - time.monotonic(),
            )
            if response.status_code != HTTPStatus.TOO_MANY_REQUESTS:
                return response
            # Random waits keep callers that were refused together from returning together.
            wait = random.uniform(longest_wait / 2, longest_wait)  # noqa: S311
            if time.monotonic() + wait > last_start:
                raise _busy(service)
            await asyncio.sleep(wait)
            longest_wait = min(longest_wait * 2, _MAX_RETRY_SECONDS)


def _busy(service: IsolatedService) -> IsolatedServiceError:
    return service.error("busy", f"The {service.label} is busy. Try again shortly.")


async def _auth_headers(service: IsolatedService) -> dict[str, str]:
    if service.auth == "none":
        return {}
    if service.auth == "shared_secret":
        return {"authorization": f"Bearer {service.shared_secret.get_secret_value()}"}
    try:
        token = await fetch_gcp_id_token(service.url)
    except GcpIdTokenUnavailableError as exc:
        raise service.error("unavailable", f"The {service.label} couldn't be reached.") from exc
    return {"authorization": f"Bearer {token}"}
