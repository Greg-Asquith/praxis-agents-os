# apps/api/services/artifacts/widgets/render_artifact_page.py

"""Adds the code-owned kit to the page of an HTML Artifact that has settings, when it is served."""

from contextlib import suppress
from html.parser import HTMLParser

from services.artifacts.widgets.render_widget_document import kit_script, kit_styles

_BLANK = " \t\n\f\r\ufeff"


class _PageStartedError(Exception):
    """Ends the parse at the first thing that isn't a comment or blank text."""


class _DoctypeFinder(HTMLParser):
    """Finds where the doctype ends, as a browser reads it: after any comments, before any tag."""

    def __init__(self, page: str) -> None:
        super().__init__()
        self.end = 0
        self._page = page

    def handle_decl(self, decl: str) -> None:
        if decl.lower().startswith("doctype"):
            line, column = self.getpos()
            start = 0
            # The parser counts lines by "\n" alone.
            for _ in range(line - 1):
                start = self._page.index("\n", start) + 1
            self.end = start + column + len(f"<!{decl}>")
        raise _PageStartedError

    def handle_comment(self, data: str) -> None:
        # A browser ends <!--> and <!---> at once. The parser reads on to the next -->.
        if data.startswith((">", "->")):
            raise _PageStartedError

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        raise _PageStartedError

    def handle_endtag(self, tag: str) -> None:
        raise _PageStartedError

    def handle_pi(self, data: str) -> None:
        raise _PageStartedError

    def unknown_decl(self, data: str) -> None:
        raise _PageStartedError

    def handle_data(self, data: str) -> None:
        if data.strip(_BLANK):
            raise _PageStartedError


def render_artifact_page(content: bytes) -> bytes:
    """Returns the page to serve. A stored page never holds the kit, so a fix reaches them all.

    The kit goes straight after the doctype. The browser then puts it in the head, before any
    script of the page, and the page keeps standards mode.
    """
    page = content.decode("utf-8", errors="replace")
    finder = _DoctypeFinder(page)
    with suppress(_PageStartedError):
        finder.feed(page)
    kit = f'<style>{kit_styles("kit.css")}</style><script data-kind="artifact">{kit_script()}</script>'
    return (page[: finder.end] + kit + page[finder.end :]).encode()
