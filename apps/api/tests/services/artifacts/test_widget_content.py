# apps/api/tests/services/artifacts/test_widget_content.py

"""Checks on a widget's stored fragment."""

import json
import re
from uuid import uuid4

import pytest

from core.exceptions.general import AppValidationError
from core.settings import settings
from integrations.google_analytics.tools.run_report import DEFINITION as GOOGLE_ANALYTICS_REPORT
from services.agents.runtime.skills import load_internal_skills
from services.agents.runtime.tools.widget_sources import WidgetSourceInput
from services.artifacts.widgets import validate_widget_content
from services.artifacts.widgets.describe_widget import describe_live_settings
from services.artifacts.widgets.input_types import ArtifactActionInput
from services.artifacts.widgets.render_artifact_page import render_artifact_page
from services.artifacts.widgets.schemas import (
    ArtifactSettings,
    WidgetAccount,
    WidgetPrompt,
    WidgetSettings,
    WidgetSlot,
    WidgetSource,
    WidgetSwitch,
    WidgetSwitchOption,
)
from services.artifacts.widgets.validate_widget_content import check_live_content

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
        ("<script>app.switch('#period', 'orders')</script>", "a switch for 'orders'"),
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
        "undeclared-switch",
        "undeclared-prompt",
        "tag-in-a-comment",
        "markup-from-text",
    ],
)
def test_refuses_what_the_frame_would_block_and_names_it(content: str, named: str) -> None:
    assert named in _problem(content)


@pytest.mark.parametrize(
    ("head", "named"),
    [
        ('<base href="https://example.com/">', "has <base>"),
        ('<form id="add"><button>Add</button></form>', "has <form>"),
        ('<meta http-equiv="refresh" content="0;url=https://example.com">', "http-equiv"),
    ],
    ids=["base", "form", "meta-refresh"],
)
def test_a_full_page_keeps_its_document_tags_but_not_one_that_connects(
    head: str, named: str
) -> None:
    page = "<!DOCTYPE html><html><head><meta charset='utf-8'>{}</head><body></body></html>"
    check_live_content(page.format(""), _WIDGET, page=True)
    with pytest.raises(AppValidationError) as refused:
        check_live_content(page.format(head), _WIDGET, page=True)
    assert named in str(refused.value)


def test_sources_that_switch_together_need_the_same_choices() -> None:
    def source(key: str, *values: str) -> WidgetSource:
        options = [WidgetSwitchOption(value=value, label=value, args={}) for value in values]
        return WidgetSource(
            key=key,
            tool_name="test_report",
            args={},
            account=WidgetAccount(
                integration_resource_id=uuid4(), provider_key="example", display_name="Example"
            ),
            agent_id=uuid4(),
            switch=WidgetSwitch(label="Period", default="week", options=options),
        )

    content = "<script>app.switch('#period', ['daily', \"totals\"])</script>"

    def check(totals: WidgetSource) -> None:
        widget = WidgetSettings(size="large", sources=[source("daily", "week", "month"), totals])
        validate_widget_content(title="Traffic", content=content, widget=widget)

    check(source("totals", "week", "month"))
    with pytest.raises(AppValidationError, match="daily, totals together"):
        check(source("totals", "week", "quarter"))


def test_a_period_reads_from_its_start_however_it_is_stored() -> None:
    period = {"end_date": "yesterday", "start_date": "7daysAgo"}
    source = WidgetSource(
        key="daily", tool_name="test_search", args={"date_ranges": [period]}, agent_id=uuid4()
    )
    [described] = describe_live_settings(ArtifactSettings(sources=[source])).sources
    assert [detail.value for detail in described.details] == ["7 days ago to yesterday"]


def test_a_lookup_is_drawn_only_by_the_calls_that_pass_it_values() -> None:
    find = WidgetSource(
        key="find",
        tool_name="test_search",
        args={},
        agent_id=uuid4(),
        inputs=[ArtifactActionInput(name="query", label="Search", example="renewal")],
    )
    declares = ArtifactSettings(sources=[find], slots=_WIDGET.slots)

    def problem(script: str) -> str:
        with pytest.raises(AppValidationError) as refused:
            check_live_content(f"<script>{script}</script>", declares, page=True)
        return str(refused.value)

    check_live_content(
        "<script>app.form('#f', 'find', draw, '#r'); app.lookup(\"find\", {})</script>",
        declares,
        page=True,
    )
    assert "takes inputs" in problem("app.onData('find', draw)")
    # A slot and an undeclared key take no values.
    assert "looks up 'orders'" in problem("app.form(box, 'orders', draw)")
    assert "looks up 'other'" in problem("app.lookup('other', {})")


def test_refuses_a_fragment_over_the_size_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "WIDGET_MAX_CONTENT_BYTES", 10)
    # Counted in bytes, not characters.
    assert "12 bytes" in _problem("ééé" * 2)


@pytest.mark.parametrize(("name", "page"), [("home-widgets", False), ("artifacts", True)])
def test_the_examples_agents_copy_pass_the_checks(name: str, page: bool) -> None:
    [skill] = [skill for skill in load_internal_skills() if skill.name == name]
    examples = re.findall(r"```html\n(.*?)```", skill.instructions, re.DOTALL)
    declared = [
        _source(WidgetSourceInput.model_validate(item))
        for block in re.findall(r"```json\n(\[.*?)```", skill.instructions, re.DOTALL)
        for item in json.loads(block)
    ]
    assert examples
    assert declared
    for example in examples:
        keys = set(re.findall(r'app\.onData\("(\w+)"', example))
        sources = [source for source in declared if source.key in keys]
        slots = [
            WidgetSlot(key=key, description="Example")
            for key in keys - {source.key for source in sources}
        ]
        prompts = [
            WidgetPrompt(key=key, text="Example")
            for key in re.findall(r'data-ask="(\w+)"', example)
        ]
        declares = WidgetSettings(size="large", slots=slots, sources=sources, prompts=prompts)
        if page:
            check_live_content(example, declares, page=True)
        else:
            validate_widget_content(title="Example", content=example, widget=declares)


def _source(item: WidgetSourceInput) -> WidgetSource:
    """Checks every choice against the tool's own arguments, as a read does."""
    source = WidgetSource(
        **item.model_dump(exclude={"account"}),
        account=WidgetAccount(
            integration_resource_id=uuid4(), provider_key="example", display_name="Example"
        ),
        agent_id=uuid4(),
    )
    schema = GOOGLE_ANALYTICS_REPORT.to_pydantic_tool().function_schema
    assert item.tool_name == GOOGLE_ANALYTICS_REPORT.name
    if source.inputs:
        schema.validator.validate_python(source.example_args())
        return source
    for option in source.option_values():
        schema.validator.validate_python(source.args_for(option))
    return source


@pytest.mark.parametrize("opening", ["<!-->", "<!--->"])
def test_the_kit_comes_before_a_script_hidden_in_a_comment_a_browser_ends_at_once(
    opening: str,
) -> None:
    page = f"{opening}<script>first()</script>--><!doctype html><p>Orders</p>"

    served = render_artifact_page(page.encode()).decode()

    assert served.index("window.app = app") < served.index("first()")
