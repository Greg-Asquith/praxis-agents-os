# apps/api/services/artifacts/platform/content_validation/utils.py

"""Checks declared dependencies without resolving or fetching content."""

import re
from html import unescape
from typing import NoReturn
from urllib.parse import unquote

from markdown_it import MarkdownIt

from core.exceptions.general import AppValidationError
from services.artifacts.html_checks import (
    SOURCE_LIST_ATTRIBUTES,
    URL_ATTRIBUTES,
    StyleReadingParser,
    is_contained_css,
    is_contained_reference,
)

_ESCAPE = re.compile(r"\\(?:u([0-9a-f]{4})|x([0-9a-f]{2})|([0-9a-f]{1,6})\s?|(.))", re.I)
_PRIVATE_PATH = re.compile(r"(?:^|[/\s'\"])(?:workspaces/|files[/?]|artifacts/)", re.I)
_MERMAID_IMAGE = re.compile(r"\bimg\s*:\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s,}]+))", re.I)


def _decode_escape(match: re.Match[str]) -> str:
    for value in match.groups()[:3]:
        if value is not None:
            codepoint = int(value, 16)
            return chr(codepoint) if 0 < codepoint <= 0x10FFFF else "\ufffd"
    return match.group(4)


def _normalise(content: str) -> str:
    # Bound decoding work and refuse deeper encodings rather than leaving them unchecked.
    for _ in range(8):
        decoded = _ESCAPE.sub(_decode_escape, unquote(unescape(content)))
        if decoded == content:
            return decoded
        content = decoded
    return _reject_dependency()


def _reject_dependency() -> NoReturn:
    raise AppValidationError(
        "Platform artifacts must contain their assets. Remove linked resources and embed images "
        "or fonts before publishing.",
        field="content",
    )


def _validate_reference(value: str) -> None:
    if not is_contained_reference(value):
        _reject_dependency()


class _DependencyParser(StyleReadingParser):
    def check_css(self, css: str, *, line: int) -> None:
        if not is_contained_css(css):
            _reject_dependency()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if value is None:
                continue
            if name in URL_ATTRIBUTES:
                _validate_reference(value)
            elif name in SOURCE_LIST_ATTRIBUTES and value.strip():
                _reject_dependency()
            elif name == "style":
                self.check_css(value, line=self.getpos()[0])
        if tag in {"base", "iframe", "object", "embed"}:
            _reject_dependency()
        if tag == "meta" and any(
            name == "http-equiv" and (value or "").lower() == "refresh" for name, value in attrs
        ):
            _reject_dependency()
        super().handle_starttag(tag, attrs)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # HTML keeps these style elements open, unlike HTMLParser.
        if tag == "style":
            _reject_dependency()
        super().handle_startendtag(tag, attrs)


def _render_markdown_for_validation(content: str) -> str:
    parser = MarkdownIt("commonmark").enable("table")
    # Retain every destination for the dependency check, including unsafe schemes.
    parser.validateLink = lambda _value: True
    tokens = parser.parse(content)
    pending = list(tokens)
    while pending:
        token = pending.pop()
        # The parser omits content beyond its nesting limit.
        if token.level >= parser.options.maxNesting - 1:
            _reject_dependency()
        pending.extend(token.children or [])
    return parser.renderer.render(tokens, parser.options, {})


def validate_platform_content(*, artifact_type: str, content: str) -> None:
    """Rejects declared asset dependencies; the serving CSP still confines inline scripts."""
    if artifact_type == "csv":
        return
    parser = _DependencyParser()
    parsed_content = (
        _render_markdown_for_validation(content) if artifact_type == "markdown" else content
    )
    parser.feed(parsed_content)
    parser.close()
    if artifact_type == "mermaid":
        for match in _MERMAID_IMAGE.finditer(content):
            _validate_reference(next(value for value in match.groups() if value is not None))
        if re.search(r"^\s*click\s", content, re.M | re.I):
            _reject_dependency()
    if _PRIVATE_PATH.search(_normalise(content)):
        _reject_dependency()
