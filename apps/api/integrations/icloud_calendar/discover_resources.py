# apps/api/integrations/icloud_calendar/discover_resources.py

"""Find the iCloud calendars that hold events and mirror each as one resource."""

import re
from urllib.parse import urljoin, urlsplit
from xml.etree.ElementTree import Element
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from core.exceptions.integration import IntegrationValidationError
from services.integrations.plugin import DiscoveredIntegrationResource

from .client import NS, PROVIDER_KEY, START_URL, ICloudCalendarClient, apple_url
from .operations.writes import identity

_PRINCIPAL = '<d:propfind xmlns:d="DAV:"><d:prop><d:current-user-principal/></d:prop></d:propfind>'
_HOME = (
    '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
    "<d:prop><c:calendar-home-set/><c:calendar-user-address-set/></d:prop></d:propfind>"
)
_CALENDARS = (
    '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" '
    'xmlns:a="http://apple.com/ns/ical/"><d:prop><d:displayname/><d:resourcetype/>'
    "<c:supported-calendar-component-set/><c:calendar-timezone/><a:calendar-color/>"
    "<d:current-user-privilege-set/></d:prop></d:propfind>"
)
_TZID = re.compile(r"^TZID:([^\r\n]{1,64})\r?$", re.MULTILINE)
_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
_MAX_ADDRESSES = 20


async def discover_resources(
    password: str,
    principal_label: str | None = None,
    _pacing_key: str = "",
):
    account = (principal_label or "").strip()
    if not account:
        raise IntegrationValidationError(
            "The iCloud Calendar connection has no Apple Account email",
            provider_key=PROVIDER_KEY,
            operation="discover_calendars",
        )
    return await find_calendars(ICloudCalendarClient(account=account, password=password))


async def find_calendars(client: ICloudCalendarClient) -> tuple[DiscoveredIntegrationResource, ...]:
    url, root = await client.propfind(
        START_URL, _PRINCIPAL, depth="0", operation="discover_calendars"
    )
    principal = _href(url, root, ".//d:current-user-principal/d:href")
    url, root = await client.propfind(principal, _HOME, depth="0", operation="discover_calendars")
    account = _account(root, principal)
    url, root = await client.propfind(
        _href(url, root, ".//c:calendar-home-set/d:href"),
        _CALENDARS,
        depth="1",
        operation="discover_calendars",
    )
    return tuple(
        resource
        for item in root.findall("d:response", NS)
        if (resource := _calendar(url, item, account)) is not None
    )


def _account(root: Element, principal: str) -> dict[str, list[str]]:
    """Returns the account's email addresses, Apple's preferred first, and every identity.

    The first address organises events Praxis creates with attendees. The identities,
    which include principal paths, recognise the account wherever iCloud names it.
    """
    hrefs = root.findall(".//c:calendar-user-address-set/d:href", NS)
    hrefs.sort(key=lambda href: href.get("preferred") != "1")
    values = [(href.text or "").strip() for href in hrefs]
    addresses: list[str] = []
    for value in values:
        if value.lower().startswith("mailto:") and "@" in value and len(value) <= 327:
            address = value[7:]
            if address.casefold() not in {item.casefold() for item in addresses}:
                addresses.append(address)
    identities = dict.fromkeys(
        identity(value) for value in [principal, *values] if value and len(value) <= 1024
    )
    return {
        "user_addresses": addresses[:_MAX_ADDRESSES],
        "user_identities": list(identities)[:_MAX_ADDRESSES],
    }


def _calendar(
    base_url: str, item: Element, account: dict[str, list[str]]
) -> DiscoveredIntegrationResource | None:
    href = item.findtext("d:href", "", NS).strip()
    components = {comp.get("name") for comp in item.findall(".//c:comp", NS)}
    # Reminders lists, the scheduling inbox, and the calendar home itself all fall out here.
    if not href or item.find(".//d:resourcetype/c:calendar", NS) is None:
        return None
    if "VEVENT" not in components:
        return None
    collection_url = apple_url(urljoin(base_url, href), operation="discover_calendars")
    name = item.findtext(".//d:displayname", "", NS).strip()
    color = _COLOR.match(item.findtext(".//a:calendar-color", "", NS).strip())
    writable = item.find(".//d:current-user-privilege-set//d:write", NS) is not None
    return DiscoveredIntegrationResource(
        resource_type="icloud_calendar",
        external_id=urlsplit(collection_url).path,
        display_name=(name or "Calendar")[:500],
        writable=writable,
        permissions_metadata={
            "collection_url": collection_url,
            "color": color.group(0) if color else None,
            "time_zone": _time_zone(item.findtext(".//c:calendar-timezone", "", NS)),
            "read_only": not writable,
            # Someone else's calendar shared with this account; its private events stay hidden.
            "shared_with_me": item.find(".//d:resourcetype/cs:shared", NS) is not None,
            **account,
        },
    )


def _href(base_url: str, root: Element, path: str) -> str:
    href = root.findtext(path, "", NS).strip()
    if not href:
        raise IntegrationValidationError(
            "iCloud Calendar didn't list any calendars for this Apple Account.",
            provider_key=PROVIDER_KEY,
            operation="discover_calendars",
        )
    return urljoin(base_url, href)


def _time_zone(vtimezone: str) -> str | None:
    match = _TZID.search(vtimezone)
    if match is None:
        return None
    try:
        return ZoneInfo(match.group(1).strip()).key
    except (ZoneInfoNotFoundError, ValueError):
        return None
