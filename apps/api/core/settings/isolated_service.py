# apps/api/core/settings/isolated_service.py

"""Settings and checks shared by the isolated services."""

from typing import Any

from pydantic import Field, SecretStr

# Providers whose signed URLs an isolated service can use. Azure and S3 adapters are pending.
ISOLATED_SERVICE_STORAGE_PROVIDERS = frozenset({"gcs", "local_fs"})

_MIN_SECRET_CHARS = 32


class IsolatedServiceSettingsMixin:
    ISOLATED_SERVICE_LOCAL_STORAGE_URL: str = Field(
        default="http://host.docker.internal:8000",
        description="Local only: the API origin as a service container reaches it.",
    )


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
