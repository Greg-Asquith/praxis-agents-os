# apps/api/utils/isolated_service.py

"""Posts one operation to an isolated service built on the shared isolation driver."""

from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, Literal

import httpx2 as httpx
from pydantic import SecretStr

from core.cloud_identity import GcpIdTokenUnavailableError, fetch_gcp_id_token

# The longest message a service sends: a dataset worker's SQL error.
MAX_MESSAGE_CHARS = 500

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

    The code is ``busy`` when no instance took the request or answered in time.
    """
    try:
        async with httpx.AsyncClient(timeout=request_seconds) as client:
            response = await client.post(
                f"{service.url}/v1/operations",
                json=payload,
                headers=await _auth_headers(service),
            )
        if response.status_code == HTTPStatus.TOO_MANY_REQUESTS:
            raise _busy(service)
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
