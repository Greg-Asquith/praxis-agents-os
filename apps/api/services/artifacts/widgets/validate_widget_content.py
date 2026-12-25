# apps/api/services/artifacts/widgets/validate_widget_content.py

"""Checks a widget fragment for anything its sandbox would block."""

import re

from core.exceptions.general import AppValidationError
from core.settings import settings
from services.artifacts.html_checks import (
    SOURCE_LIST_ATTRIBUTES,
    URL_ATTRIBUTES,
    StyleReadingParser,
    is_contained_css,
    is_contained_reference,
)
from services.artifacts.widgets.schemas import WidgetSettings

WIDGET_TITLE_MAX_LENGTH = 60
_MAX_REPORTED_PROBLEMS = 8
_DOCUMENT_TAGS = frozenset({"html", "head", "body"})
_REFUSED_TAGS = {
    "base": "sets a base URL",
    "embed": "embeds outside content",
    "frame": "is a frame",
    "frameset": "is a frame",
    "iframe": "is a frame",
    "link": "loads an outside resource",
    "meta": "is a document tag",
    "object": "embeds outside content",
}
# Read from the raw text, because a browser can find a tag where Python's parser sees a comment.
_REFUSED_TAG = re.compile(rf"<({'|'.join(_REFUSED_TAGS)})[\t\n\f\r />]", re.I)
# The served policy stops a script from turning text into markup.
_MARKUP_FROM_TEXT = re.compile(
    r"\b(innerHTML|outerHTML|insertAdjacentHTML|createContextualFragment|DOMParser|document\.write)"
)
# Finds the keys a script writes out. One it works out as it runs isn't checked.
_ON_DATA_KEY = re.compile(r"""\bapp\.onData\(\s*(["'])(.*?)\1""")
_SWITCH_KEYS = re.compile(r"""\bapp\.switch\([^,()]+,\s*(\[[^\]]*\]|"[^"]*"|'[^']*')""")
_QUOTED = re.compile(r"""(["'])(.*?)\1""")
_LINK_TAGS = frozenset({"a", "area"})
# The app opens only these pages from a widget. Matches WIDGET_LINK_SECTIONS in the web app.
WIDGET_LINK_SECTIONS = (
    "agents",
    "artifacts",
    "conversations",
    "files",
    "integrations",
    "knowledge",
    "memories",
    "schedules",
    "skills",
)
_APP_LINK = re.compile(rf"/(?:{'|'.join(WIDGET_LINK_SECTIONS)})(?:/[A-Za-z0-9_-]+)?")


def _is_widget_link(value: str) -> bool:
    return (
        value.startswith("#")
        or value.lower().startswith("https://")
        or _APP_LINK.fullmatch(value) is not None
    )


class _WidgetParser(StyleReadingParser):
    def __init__(self, widget: WidgetSettings) -> None:
        super().__init__()
        self.problems: list[str] = []
        self._data_keys = {item.key for item in (*widget.slots, *widget.sources)}
        self._switches = {s.key: s.option_values() for s in widget.sources if s.switch}
        self._prompt_keys = {prompt.key for prompt in widget.prompts}

    def check_text(self, content: str) -> None:
        def line(match: re.Match[str]) -> int:
            return content.count("\n", 0, match.start()) + 1

        for match in _REFUSED_TAG.finditer(content):
            tag = match[1].lower()
            self._report(f"has <{tag}>, which {_REFUSED_TAGS[tag]}. Remove it", line=line(match))
        for match in _MARKUP_FROM_TEXT.finditer(content):
            self._report(
                f"uses {match[1]}, which the sandbox blocks. Use app.text, app.list, or app.el",
                line=line(match),
            )
        for match in _ON_DATA_KEY.finditer(content):
            if match[2] not in self._data_keys:
                self._report(
                    f"reads {match[2][:40]!r} with app.onData, which isn't in slots or sources",
                    line=line(match),
                )
        for match in _SWITCH_KEYS.finditer(content):
            keys = [quoted[2] for quoted in _QUOTED.finditer(match[1])]
            unknown = [key for key in keys if key not in self._switches]
            for key in unknown:
                self._report(
                    f"draws a switch for {key[:40]!r}, which isn't a source with a switch",
                    line=line(match),
                )
            if not unknown and len({tuple(self._switches[key]) for key in keys}) > 1:
                self._report(
                    f"switches {', '.join(keys)} together. Give them the same option values, in "
                    "the same order, and the same default",
                    line=line(match),
                )

    def _report(self, problem: str, *, line: int | None = None) -> None:
        self.problems.append(f"line {line or self.getpos()[0]} {problem}")

    def check_css(self, css: str, *, line: int) -> None:
        if not is_contained_css(css):
            self._report(
                "has CSS that loads something from outside (url(), @import, or image-set). "
                "Use the kit's tokens and inline SVG",
                line=line,
            )

    def _check_reference(self, tag: str, name: str, value: str) -> None:
        if tag in _LINK_TAGS and name == "href":
            if not _is_widget_link(value):
                self._report(
                    f"links to {value[:80]!r}. Link to an app page such as /artifacts/ARTIFACT_ID, "
                    "with no query string, or to a full https: URL"
                )
        elif not is_contained_reference(value):
            fix = "Use app.chart" if tag == "script" else "Use inline SVG or a data: image"
            self._report(
                f"loads {value[:80]!r} in <{tag} {name}>. Widgets can't load anything from "
                f"outside. {fix}"
            )

    def handle_decl(self, decl: str) -> None:
        if decl.lower().startswith("doctype"):
            self._report("has a doctype. Write a fragment, not a full page")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _DOCUMENT_TAGS:
            self._report(f"has <{tag}>. Write a fragment, not a full page")
        for name, value in attrs:
            value = (value or "").strip()
            if name == "data-ask" and value not in self._prompt_keys:
                self._report(f"has data-ask={value[:40]!r}, which isn't in prompts")
            if not value:
                continue
            if name in URL_ATTRIBUTES:
                self._check_reference(tag, name, value)
            elif name in SOURCE_LIST_ATTRIBUTES:
                self._report(f"uses {name} on <{tag}>. Remove it")
            elif name == "style":
                self.check_css(value, line=self.getpos()[0])
        super().handle_starttag(tag, attrs)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # Browsers keep a self-closed style element open and read the rest as CSS.
        if tag == "style":
            self._report("has a self-closed <style/>. Close it with </style>")
            return
        super().handle_startendtag(tag, attrs)


def validate_widget_content(*, title: str, content: str, widget: WidgetSettings) -> bytes:
    """Returns the fragment's bytes, or raises an error that names each construct to fix."""
    if not 1 <= len(title.strip()) <= WIDGET_TITLE_MAX_LENGTH:
        raise AppValidationError(
            f"A widget title is 1 to {WIDGET_TITLE_MAX_LENGTH} characters", field="title"
        )
    if not content.strip():
        raise AppValidationError("The widget has no content", field="content")
    data = content.encode("utf-8")
    if len(data) > settings.WIDGET_MAX_CONTENT_BYTES:
        raise AppValidationError(
            f"The widget is {len(data):,} bytes; the limit is "
            f"{settings.WIDGET_MAX_CONTENT_BYTES:,}. Show less, or summarise the data first.",
            field="content",
        )
    parser = _WidgetParser(widget)
    parser.feed(content)
    parser.close()
    parser.check_text(content)
    if parser.problems:
        shown = parser.problems[:_MAX_REPORTED_PROBLEMS]
        more = len(parser.problems) - len(shown)
        suffix = f" And {more} more." if more else ""
        raise AppValidationError(
            "Fix the widget and try again: " + "; ".join(shown) + "." + suffix,
            field="content",
            details={"problems": shown},
        )
    return data
