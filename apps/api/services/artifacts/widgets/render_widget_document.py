# apps/api/services/artifacts/widgets/render_widget_document.py

"""Wraps a stored widget fragment in the code-owned kit when it is served."""

from functools import cache
from html import escape
from pathlib import Path

from services.artifacts.widgets.schemas import WidgetSettings

_KIT_DIR = Path(__file__).resolve().parent.parent / "widget_kit"


@cache
def kit_styles(*names: str) -> str:
    return "".join((_KIT_DIR / name).read_text(encoding="utf-8") for name in names)


@cache
def kit_script() -> str:
    # The parts share one function scope and run in filename order.
    parts = sorted((_KIT_DIR / "scripts").glob("*.js"))
    script = "\n".join(part.read_text(encoding="utf-8") for part in parts)
    return f'(() => {{\n"use strict"\n{script}\n}})()'


def render_widget_document(*, title: str, content: bytes, settings: WidgetSettings | None) -> bytes:
    """Returns the page to serve. Stored fragments never hold the kit, so a fix reaches them all."""
    css, script = kit_styles("kit.css", "widget.css"), kit_script()
    size = settings.size if settings is not None else "small"
    fragment = content.decode("utf-8", errors="replace")
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)}</title><style>{css}</style><script>{script}</script></head>"
        f'<body data-size="{size}">{fragment}</body></html>'
    ).encode()
