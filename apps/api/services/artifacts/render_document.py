# apps/api/services/artifacts/render_document.py

"""Render Markdown and CSV artifacts as static, script-free HTML pages."""

import csv
import io
from html import escape

import nh3
from markdown_it import MarkdownIt

RENDERED_ARTIFACT_TYPES = frozenset({"markdown", "csv"})
# Parsing Markdown costs about a second per megabyte, so longer documents open as source text.
_MAX_RENDERED_MARKDOWN_BYTES = 1024 * 1024

_STYLE = """
:root { color-scheme: light dark; }
body { margin: 0; font: 15px/1.6 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { box-sizing: border-box; max-width: 52rem; margin: 0 auto; padding: 2rem 1.5rem 4rem; }
main.wide { max-width: none; }
h1, h2, h3, h4 { line-height: 1.25; margin: 1.6em 0 0.6em; }
h1:first-child, h2:first-child { margin-top: 0; }
a { color: LinkText; }
img { max-width: 100%; }
pre, code { font: 13px/1.5 ui-monospace, SFMono-Regular, Menlo, monospace; }
pre { overflow: auto; padding: 0.9rem 1rem; border-radius: 6px; background: rgb(127 127 127 / 0.12); }
:not(pre) > code { padding: 0.1em 0.3em; border-radius: 4px; background: rgb(127 127 127 / 0.12); }
blockquote { margin: 1em 0; padding-left: 1em; border-left: 3px solid rgb(127 127 127 / 0.4); }
table { border-collapse: collapse; margin: 1em 0; }
th, td { padding: 0.45rem 0.75rem; border: 1px solid rgb(127 127 127 / 0.3); text-align: left; vertical-align: top; }
thead th { position: sticky; top: 0; background: Canvas; }
tbody tr:nth-child(even) { background: rgb(127 127 127 / 0.06); }
hr { border: 0; border-top: 1px solid rgb(127 127 127 / 0.3); }
"""

_ATTRIBUTES = {tag: set(values) for tag, values in nh3.ALLOWED_ATTRIBUTES.items()} | {
    "th": {"align", "colspan", "rowspan", "style"},
    "td": {"align", "colspan", "rowspan", "style"},
}
_MARKDOWN = MarkdownIt("commonmark").enable("table").enable("strikethrough")


def _page(*, title: str, body: str, wide: bool = False) -> bytes:
    main_class = ' class="wide"' if wide else ""
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)}</title><style>{_STYLE}</style></head>"
        f"<body><main{main_class}>{body}</main></body></html>"
    ).encode()


def _markdown_body(text: str) -> str:
    # Raw HTML is kept, as in the in-app preview, then cleaned; the CSP blocks scripts anyway.
    return nh3.clean(
        _MARKDOWN.render(text),
        attributes=_ATTRIBUTES,
        # Table cells keep their alignment and no other inline style.
        filter_style_properties={"text-align"},
        link_rel="noopener noreferrer nofollow",
        strip_comments=True,
    )


def _csv_body(text: str) -> str:
    try:
        rows = list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error:
        return f"<pre>{escape(text)}</pre>"
    if not rows:
        return ""
    head = "".join(f"<th>{escape(cell)}</th>" for cell in rows[0])
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>" for row in rows[1:]
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def render_artifact_document(*, artifact_type: str, title: str, content: bytes) -> bytes:
    text = content.decode("utf-8", errors="replace")
    if artifact_type == "csv":
        return _page(title=title, body=_csv_body(text), wide=True)
    if len(content) > _MAX_RENDERED_MARKDOWN_BYTES:
        return _page(title=title, body=f"<pre>{escape(text)}</pre>")
    return _page(title=title, body=_markdown_body(text))
