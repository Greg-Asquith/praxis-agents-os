# apps/api/services/artifacts/html_checks.py

"""Finds references that HTML or CSS would load from outside the document."""

import re
from html.parser import HTMLParser

URL_ATTRIBUTES = frozenset(
    {"src", "href", "xlink:href", "poster", "data", "action", "formaction", "background"}
)
# Alternate source lists and nested documents.
SOURCE_LIST_ATTRIBUTES = frozenset({"srcset", "imagesrcset", "srcdoc", "ping"})
_INLINE_DATA = re.compile(
    r"data:(?:image/(?:png|jpeg|gif|webp|avif)|font/(?:woff2?|ttf|otf));base64,[a-z0-9+/=\s]+\Z",
    re.I,
)
_CSS_URL = re.compile(r"\burl\s*+\(", re.I)
_CSS_ESCAPE = re.compile(r"\\(?:([0-9a-f]{1,6})(?:\r\n|[\t\n\f\r ])?|(\r\n|[\s\S]))", re.I)
# Imports and image-set string sources can load something without url().
_CSS_IMPORT = re.compile(r"@import\b|\b(?:-webkit-)?image-set\s*\(", re.I)


def is_contained_reference(value: str) -> bool:
    """Checks whether a URL is empty, a fragment identifier, or inline image or font data."""
    value = value.strip()
    return not value or value.startswith("#") or _INLINE_DATA.fullmatch(value) is not None


def _strip_css_comments(content: str) -> str | None:
    pieces = []
    cursor = 0
    while (start := content.find("/*", cursor)) != -1:
        pieces.append(content[cursor:start])
        end = content.find("*/", start + 2)
        if end == -1:
            return None
        cursor = end + 2
    pieces.append(content[cursor:])
    return "".join(pieces)


def _decode_css_escape(match: re.Match[str]) -> str:
    if match.group(1) is not None:
        codepoint = int(match.group(1), 16)
        return chr(codepoint) if 0 < codepoint <= 0x10FFFF else "\ufffd"
    value = match.group(2)
    return "" if value in {"\r\n", "\n", "\f", "\r"} else value


def is_contained_css(content: str) -> bool:
    """Checks whether CSS loads nothing from outside. False for CSS that can't be read."""
    stripped = _strip_css_comments(content)
    if stripped is None:
        return False
    stripped = _CSS_ESCAPE.sub(_decode_css_escape, stripped)
    if _CSS_IMPORT.search(stripped):
        return False
    cursor = 0
    while match := _CSS_URL.search(stripped, cursor):
        end = stripped.find(")", match.end())
        if end == -1:
            return False
        value = stripped[match.end() : end].strip()
        if len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0]:
            value = value[1:-1]
        if not is_contained_reference(value):
            return False
        cursor = end + 1
    return True


class StyleReadingParser(HTMLParser):
    """Collects each style element and passes its text to `check_css` with its line."""

    def __init__(self) -> None:
        super().__init__()
        self._style_chunks: list[str] | None = None
        self._style_line = 0

    def check_css(self, css: str, *, line: int) -> None:
        raise NotImplementedError

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "style":
            self._style_chunks = []
            self._style_line = self.getpos()[0]

    def handle_data(self, data: str) -> None:
        if self._style_chunks is not None:
            self._style_chunks.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "style" and self._style_chunks is not None:
            css = "".join(self._style_chunks)
            self._style_chunks = None
            self.check_css(css, line=self._style_line)

    def close(self) -> None:
        super().close()
        self.handle_endtag("style")
