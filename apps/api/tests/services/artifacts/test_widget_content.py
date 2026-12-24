# apps/api/tests/services/artifacts/test_widget_content.py

"""Checks on a widget's stored fragment."""

import re

import pytest

from core.exceptions.general import AppValidationError
from core.settings import settings
from services.agents.runtime.skills import load_internal_skills
from services.artifacts.widgets import validate_widget_content
from services.artifacts.widgets.schemas import WidgetPrompt, WidgetSettings, WidgetSlot

_WIDGET = WidgetSettings(
    size="small",
    slots=[WidgetSlot(key="orders", description="Open orders")],
    prompts=[WidgetPrompt(key="review", text="Review the open orders")],
)


def _problem(content: str) -> str:
    with pytest.raises(AppValidationError) as refused:
        validate_widget_content(title="Launch", content=content, widget=_WIDGET)
    return str(refused.value)


def test_accepts_a_fragment_that_loads_nothing_from_outside() -> None:
    content = (
        "<style>.x { background: url(data:image/png;base64,AAAA) }</style>"
        '<a href="/schedules/abc-1">Schedule</a><a href="https://example.com/?a=1">Site</a>'
        '<svg><use href="#mark"/></svg><button data-ask="review">Review</button><script>app.onData("orders", () => {})</script>'
    )
    assert validate_widget_content(title="Launch", content=content, widget=_WIDGET) == (
        content.encode()
    )


@pytest.mark.parametrize(
    ("content", "named"),
    [
        ('<p>\n<img src="https://example.com/pixel.png">', "line 2 loads"),
        ("<html><p>Hi</p></html>", "<html>"),
        ('<a href="/settings/members">Members</a>', "links to"),
        ('<script>\napp.onData("sales", () => {})</script>', "line 2 reads 'sales'"),
        ('<button data-ask="sales">Ask</button>', "data-ask='sales'"),
        # A browser ends the comment at its first ">", so this link would load.
        ('<!-->\n<LINK rel="preconnect" href="https://example.com">-->', "line 2 has <link>"),
        ('<script>document.body.innerHTML = "<b>Hi</b>"</script>', "uses innerHTML"),
    ],
    ids=[
        "outside-reference",
        "document-tag",
        "app-page-not-allowed",
        "undeclared-slot",
        "undeclared-prompt",
        "tag-in-a-comment",
        "markup-from-text",
    ],
)
def test_refuses_what_the_frame_would_block_and_names_it(content: str, named: str) -> None:
    assert named in _problem(content)


def test_refuses_a_fragment_over_the_size_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "WIDGET_MAX_CONTENT_BYTES", 10)
    # Counted in bytes, not characters.
    assert "12 bytes" in _problem("ééé" * 2)


def test_the_examples_agents_copy_pass_the_checks() -> None:
    [skill] = [skill for skill in load_internal_skills() if skill.name == "home-widgets"]
    examples = re.findall(r"```html\n(.*?)```", skill.instructions, re.DOTALL)
    assert examples
    for example in examples:
        slots = [
            WidgetSlot(key=key, description="Example")
            for key in re.findall(r'app\.onData\("(\w+)"', example)
        ]
        prompts = [
            WidgetPrompt(key=key, text="Example")
            for key in re.findall(r'data-ask="(\w+)"', example)
        ]
        validate_widget_content(
            title="Example",
            content=example,
            widget=WidgetSettings(size="large", slots=slots, prompts=prompts),
        )
