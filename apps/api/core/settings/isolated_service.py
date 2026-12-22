# apps/api/core/settings/isolated_service.py

"""Checks shared by the settings of the isolated services."""

from typing import Any

from pydantic import SecretStr

_MIN_SECRET_CHARS = 32


def normalize_service_url(value: Any, *, name: str) -> str | None:
    """Returns a service's base URL without its last slash, or None when it is blank."""
    url = str(value or "").strip()
    if not url:
        return None
    if not url.startswith(("http://", "https://")):
        raise ValueError(f"{name} must start with http:// or https://")
    return url.rstrip("/")


def require_shared_secret(auth: str, secret: SecretStr, *, name: str) -> None:
    """Requires a long secret when a service authenticates callers by one."""
    if auth == "shared_secret" and len(secret.get_secret_value()) < _MIN_SECRET_CHARS:
        raise ValueError(f"{name} must be at least {_MIN_SECRET_CHARS} characters")
