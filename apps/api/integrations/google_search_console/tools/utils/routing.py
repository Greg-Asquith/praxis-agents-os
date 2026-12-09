# apps/api/integrations/google_search_console/tools/utils/routing.py

"""Route requested URLs to selected Search Console properties."""

import re
from collections.abc import Sequence
from urllib.parse import SplitResult, urlsplit

from pydantic_ai import ModelRetry

from integrations.google_search_console.references import (
    MAX_SEARCH_CONSOLE_URL_LENGTH,
    GoogleSearchConsoleUrlReference,
)
from services.integrations.context.domain import ResolvedContextEntry

_PERCENT_ENCODED = re.compile(r"%([0-9A-Fa-f]{2})")
_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def url_references_for_entries(
    entries: Sequence[ResolvedContextEntry],
    urls: Sequence[str],
) -> list[GoogleSearchConsoleUrlReference]:
    """Return one ordered scoped reference per valid, uniquely requested URL."""
    return _url_references_for_entries(
        entries,
        urls,
        action="inspect",
        max_urls=10,
    )


def sitemap_references_for_entries(
    entries: Sequence[ResolvedContextEntry],
    urls: Sequence[str],
) -> list[GoogleSearchConsoleUrlReference]:
    """Return one ordered writable-preferred reference per requested sitemap URL."""
    return _url_references_for_entries(
        entries,
        urls,
        action="submit",
        max_urls=20,
        prefer_writable=True,
    )


def indexing_references_for_entries(
    entries: Sequence[ResolvedContextEntry],
    urls: Sequence[str],
) -> list[GoogleSearchConsoleUrlReference]:
    """Return one ordered writable-preferred reference per Indexing API URL."""
    return _url_references_for_entries(
        entries,
        urls,
        action="notify",
        max_urls=20,
        prefer_writable=True,
    )


def _url_references_for_entries(
    entries: Sequence[ResolvedContextEntry],
    urls: Sequence[str],
    *,
    action: str,
    max_urls: int,
    prefer_writable: bool = False,
) -> list[GoogleSearchConsoleUrlReference]:
    if not urls:
        raise ModelRetry(f"Provide at least one URL to {action}.")
    if len(urls) > max_urls:
        raise ModelRetry(f"{action.capitalize()} no more than {max_urls} URLs at a time.")
    normalized_urls: list[tuple[str, SplitResult]] = []
    seen: set[str] = set()
    for value in urls:
        url = value.strip()
        if len(url) > MAX_SEARCH_CONSOLE_URL_LENGTH:
            raise ModelRetry(
                f"Each URL must contain no more than {MAX_SEARCH_CONSOLE_URL_LENGTH:,} characters."
            )
        parsed = urlsplit(url)
        if _has_ambiguous_characters(url, parsed):
            raise ModelRetry(
                f"Remove backslashes, control characters, and spaces in the host from {value!r}."
            )
        if not _valid_http_url(parsed):
            raise ModelRetry(f"{value!r} is not a valid HTTP or HTTPS URL without credentials.")
        canonical_path = _canonical_path(parsed.path)
        if canonical_path != parsed.path:
            canonical_url = parsed._replace(path=canonical_path).geturl()
            raise ModelRetry(f"Use {canonical_url!r} instead of {url!r}.")
        if url in seen:
            raise ModelRetry(f"The URL {url!r} was provided more than once.")
        seen.add(url)
        normalized_urls.append((url, parsed))

    references: list[GoogleSearchConsoleUrlReference] = []
    for url, parsed in normalized_urls:
        entry = _matching_entry(entries, parsed, prefer_writable=prefer_writable)
        if entry is None:
            raise ModelRetry(
                f"The URL {url!r} does not match a selected Search Console property. "
                "Ask the user to select its property and try again."
            )
        references.append(
            GoogleSearchConsoleUrlReference(
                site_url=entry.external_id,
                url=url,
                label=url[:500],
                description="Search Console URL",
                scope_label=entry.display_name,
            )
        )
    return references


def _matching_entry(
    entries: Sequence[ResolvedContextEntry],
    url: SplitResult,
    *,
    prefer_writable: bool,
) -> ResolvedContextEntry | None:
    prefix_matches: list[tuple[int, ResolvedContextEntry]] = []
    domain_matches: list[ResolvedContextEntry] = []
    hostname = (url.hostname or "").lower()
    for entry in entries:
        site_url = entry.external_id
        if site_url.startswith("sc-domain:"):
            domain = site_url.removeprefix("sc-domain:").lower()
            if hostname == domain or hostname.endswith(f".{domain}"):
                domain_matches.append(entry)
            continue
        site = urlsplit(site_url)
        if (
            site.scheme.lower() == url.scheme.lower()
            and (site.hostname or "").lower() == hostname
            and site.port == url.port
            and url.path.startswith(site.path)
        ):
            prefix_matches.append((len(site_url), entry))
    has_writable_match = any(entry.write_allowed for _, entry in prefix_matches) or any(
        entry.write_allowed for entry in domain_matches
    )
    if prefer_writable and has_writable_match:
        prefix_matches = [item for item in prefix_matches if item[1].write_allowed]
        domain_matches = [entry for entry in domain_matches if entry.write_allowed]
    if prefix_matches:
        return max(prefix_matches, key=lambda item: item[0])[1]
    return domain_matches[0] if domain_matches else None


def _has_ambiguous_characters(url: str, value: SplitResult) -> bool:
    # Python and browsers disagree on the host when a URL contains these characters.
    return (
        "\\" in url
        or any(not char.isprintable() for char in url)
        or any(char.isspace() for char in value.netloc)
    )


def _valid_http_url(value: SplitResult) -> bool:
    try:
        valid_port = value.port is None or value.port > 0
    except ValueError:
        return False
    return (
        valid_port
        and value.scheme.lower() in {"http", "https"}
        and bool(value.hostname)
        and value.username is None
        and value.password is None
    )


def _canonical_path(path: str) -> str:
    """Decodes unreserved characters and removes dot segments as RFC 3986 does."""
    decoded = _PERCENT_ENCODED.sub(
        lambda match: (
            char if (char := chr(int(match.group(1), 16))) in _UNRESERVED else match.group(0)
        ),
        path,
    )
    output: list[str] = []
    segments = decoded.split("/")
    for segment in segments:
        if segment == "..":
            if len(output) > 1:
                output.pop()
        elif segment != ".":
            output.append(segment)
    if segments[-1] in {".", ".."}:
        output.append("")
    return "/".join(output)
