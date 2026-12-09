# apps/api/integrations/google_search_console/discover_resources.py

"""Discover Google Search Console properties visible to one credential."""

from typing import Any

from core.exceptions.integration import IntegrationValidationError
from services.integrations.http import IntegrationRequestPolicy
from services.integrations.plugin import DiscoveredIntegrationResource

from .client import CREATOR_PROFILE_PREFIX, GoogleSearchConsoleClient, normalize_site_url

WEBMASTERS_SCOPE = "https://www.googleapis.com/auth/webmasters"
INDEXING_SCOPE = "https://www.googleapis.com/auth/indexing"
_WRITE_PERMISSION_LEVELS = frozenset({"siteOwner"})
_PROPERTY_TYPE_ORDER = {"domain": 0, "url_prefix": 1, "creator_profile": 2}
_PLATFORM_NAMES = {"youtube": "YouTube", "instagram": "Instagram", "tiktok": "TikTok", "x": "X"}


async def discover_resources(
    credential_value: str,
    _principal_label: str | None = None,
    _pacing_key: str = "",
) -> tuple[DiscoveredIntegrationResource, ...]:
    async def access_token(_force: bool) -> str:
        return credential_value

    return await discover_google_search_console_sites(GoogleSearchConsoleClient(access_token))


async def discover_google_search_console_sites(
    client: GoogleSearchConsoleClient,
) -> tuple[DiscoveredIntegrationResource, ...]:
    payload = await client.webmasters_get(
        "sites",
        operation="list_sites",
        policy=IntegrationRequestPolicy.READ,
    )
    if not isinstance(payload, dict):
        raise _invalid_sites_response()
    site_entries = payload.get("siteEntry", [])
    if not isinstance(site_entries, list):
        raise _invalid_sites_response()

    resources: dict[str, DiscoveredIntegrationResource] = {}
    sort_keys: dict[str, tuple[int, str]] = {}
    for item in site_entries:
        if not isinstance(item, dict):
            continue
        permission_level = str(item.get("permissionLevel", "")).strip()
        if permission_level == "siteUnverifiedUser":
            continue
        try:
            external_id = normalize_site_url(str(item.get("siteUrl", "")))
        except IntegrationValidationError:
            continue
        if external_id in resources:
            continue
        property_type, display_name, metadata = _site_presentation(external_id, item)
        # Sitemaps, inspection, and indexing don't apply to creator profiles.
        writable = (
            permission_level in _WRITE_PERMISSION_LEVELS and property_type != "creator_profile"
        )
        resources[external_id] = DiscoveredIntegrationResource(
            resource_type="google_search_console_site",
            external_id=external_id,
            display_name=display_name,
            parent_external_id=None,
            writable=writable,
            required_write_scopes=(WEBMASTERS_SCOPE,) if writable else (),
            permissions_metadata={
                "permission_level": permission_level,
                "property_type": property_type,
                **metadata,
            },
        )
        sort_keys[external_id] = (_PROPERTY_TYPE_ORDER[property_type], display_name.casefold())
    return tuple(resources[key] for key in sorted(resources, key=sort_keys.__getitem__))


def _site_presentation(site_url: str, item: dict[str, Any]) -> tuple[str, str, dict[str, str]]:
    if site_url.startswith("sc-domain:"):
        return "domain", site_url.removeprefix("sc-domain:"), {}
    if not site_url.startswith(CREATOR_PROFILE_PREFIX):
        return "url_prefix", site_url, {}
    platform_property = item.get("platformProperty")
    if not isinstance(platform_property, dict):
        platform_property = {}
    metadata = {
        key: value
        for key in ("platform", "handle")
        if (value := _bounded_value(platform_property.get(key)))
    }
    platform_name = _PLATFORM_NAMES.get(metadata.get("platform", ""))
    handle = metadata.get("handle")
    display_name = (
        f"{platform_name} · {handle}"
        if platform_name and handle
        else site_url.removeprefix(CREATOR_PROFILE_PREFIX)
    )
    return "creator_profile", display_name, metadata


def _bounded_value(value: Any) -> str:
    return " ".join(value.split())[:200] if isinstance(value, str) else ""


def _invalid_sites_response() -> IntegrationValidationError:
    return IntegrationValidationError(
        "Google Search Console returned an invalid sites response",
        provider_key="google_search_console",
        operation="list_sites",
    )
