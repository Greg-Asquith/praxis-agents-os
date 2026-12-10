# apps/api/services/integrations/email_addresses.py

"""Email address lists that calendar and mail tools send to."""

import re

_EMAIL = re.compile(r"[^\s@<>\"',;]+@[^\s@<>\"',;]+\.[^\s@<>\"',;]+")


def _well_formed(value: str) -> bool:
    return len(value) <= 320 and _EMAIL.fullmatch(value) is not None


def is_address(value: str) -> bool:
    """Returns whether the value is one plain ASCII address that SMTP can send to."""
    return value.isascii() and _well_formed(value)


def validate_addresses(addresses: list[str], *, limit: int, field: str) -> list[str]:
    """Returns trimmed, de-duplicated addresses after checking their form and count.

    Raises:
        ValueError: If an address is malformed or the list is empty or too long.
    """
    result: list[str] = []
    seen: set[str] = set()
    for value in addresses:
        address = value.strip()
        if not _well_formed(address):
            raise ValueError(f"{field} must contain email addresses, such as dana@example.com.")
        if address.casefold() not in seen:
            seen.add(address.casefold())
            result.append(address)
    if not 1 <= len(result) <= limit:
        raise ValueError(f"{field} must contain 1 to {limit} email addresses.")
    return result
