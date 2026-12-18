# apps/api/tests/services/agent_runs/test_validate_override_args.py

"""Security-boundary tests for governed tool argument overrides."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import BaseModel, Field

from core.exceptions.general import AppValidationError
from services.agent_runs.validate_override_args import validate_and_canonicalize_override_args
from services.agents.runtime.tools.contract import (
    RECORDS_FIELD_MAX_ROWS,
    RuntimeToolDefinition,
    ToolFieldColumn,
    ToolFieldPresentation,
    ToolPresentation,
)

pytestmark = pytest.mark.asyncio


def _call(tool_name: str, args: dict[str, object]) -> SimpleNamespace:
    return SimpleNamespace(tool_name=tool_name, args=args)


def _records_tool(_rows: list[dict[str, str | int | float]]) -> str:
    return "ok"


def _records_definition(
    *,
    editable: bool = True,
    min_rows: int = 0,
    required_text: bool = False,
    required_match_type: bool = False,
) -> RuntimeToolDefinition:
    return RuntimeToolDefinition(
        name="records_write",
        function=_records_tool,
        description="Write declared records.",
        presentation=ToolPresentation(
            arg_fields=(
                ToolFieldPresentation(
                    key="rows",
                    label="Rows",
                    format="records",
                    editable=editable,
                    min_rows=min_rows,
                    columns=(
                        ToolFieldColumn(key="text", label="Text", required=required_text),
                        ToolFieldColumn(
                            key="match_type",
                            label="Match Type",
                            options=("EXACT", "PHRASE"),
                            required=required_match_type,
                            default_value="EXACT",
                        ),
                        ToolFieldColumn(key="tags", label="Tags", format="list"),
                        ToolFieldColumn(
                            key="attributes", label="Attributes", format="keyvalue", max_entries=3
                        ),
                    ),
                ),
            )
        ),
    )


async def test_locked_field_override_is_rejected() -> None:
    with pytest.raises(AppValidationError, match="not editable") as exc_info:
        await validate_and_canonicalize_override_args(
            AsyncMock(),
            actor=SimpleNamespace(),
            workspace=SimpleNamespace(),
            membership=SimpleNamespace(),
            run=SimpleNamespace(conversation_id=uuid4()),
            tool_call=_call(
                "create_artifact",
                {"title": "Plan", "artifact_type": "document", "content": "Draft"},
            ),
            override_args={
                "title": "Plan",
                "artifact_type": "code",
                "content": "Draft",
            },
        )

    assert exc_info.value.details["locked_fields"] == ["artifact_type"]


SHAREPOINT_UPDATE = {
    "file": {
        "version": 1,
        "entity_kind": "sharepoint_drive_item",
        "drive_id": "drive",
        "item_id": "file",
    },
    "expected_version": '"version-1"',
    "content": "Text",
}


async def _override_sharepoint_update(override):
    return await validate_and_canonicalize_override_args(
        AsyncMock(),
        actor=SimpleNamespace(),
        workspace=SimpleNamespace(),
        membership=SimpleNamespace(),
        run=SimpleNamespace(conversation_id=uuid4()),
        tool_call=_call("sharepoint_update_file", SHAREPOINT_UPDATE),
        override_args=override,
    )


async def test_locked_reference_ignores_submitted_display_details(monkeypatch) -> None:
    resolve = AsyncMock(side_effect=lambda _authorized, *, values, **_kwargs: values)
    monkeypatch.setattr(
        "services.agents.runtime.entity_references.service.authorize_entity_field", AsyncMock()
    )
    monkeypatch.setattr(
        "services.agents.runtime.entity_references.service.resolve_authorized_references", resolve
    )
    file = SHAREPOINT_UPDATE["file"] | {"label": "Browser hint", "name": "Browser hint"}

    await _override_sharepoint_update(SHAREPOINT_UPDATE | {"file": file})

    # Only the agent's own reference reaches the resolver, never the submitted details.
    assert resolve.await_args.kwargs["values"] == [SHAREPOINT_UPDATE["file"]]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("file", SHAREPOINT_UPDATE["file"] | {"drive_id": "other"}),
        ("file", SHAREPOINT_UPDATE["file"] | {"item_id": "other"}),
        ("file", None),
        ("expected_version", '"version-2"'),
    ],
)
async def test_locked_sharepoint_target_and_version_cannot_change(field, value) -> None:
    with pytest.raises(AppValidationError, match="not editable") as exc_info:
        await _override_sharepoint_update(SHAREPOINT_UPDATE | {field: value})

    assert exc_info.value.details["locked_fields"] == [field]


async def test_declared_editable_field_override_is_preserved() -> None:
    override = {
        "title": "Revised plan",
        "artifact_type": "document",
        "content": "Draft",
    }

    result = await validate_and_canonicalize_override_args(
        AsyncMock(),
        actor=SimpleNamespace(),
        workspace=SimpleNamespace(),
        membership=SimpleNamespace(),
        run=SimpleNamespace(conversation_id=uuid4()),
        tool_call=_call(
            "create_artifact",
            {"title": "Plan", "artifact_type": "document", "content": "Draft"},
        ),
        override_args=override,
    )

    assert result == override


async def test_entity_field_rejects_legacy_raw_identifier() -> None:
    with pytest.raises(AppValidationError, match="older raw target identifier"):
        await validate_and_canonicalize_override_args(
            AsyncMock(),
            actor=SimpleNamespace(),
            workspace=SimpleNamespace(),
            membership=SimpleNamespace(),
            run=SimpleNamespace(conversation_id=uuid4()),
            tool_call=_call("read_file", {"file_id": str(uuid4()), "mode": "content"}),
            override_args=None,
        )


async def test_omitted_optional_entity_lists_do_not_block_approval() -> None:
    result = await validate_and_canonicalize_override_args(
        AsyncMock(),
        actor=SimpleNamespace(),
        workspace=SimpleNamespace(),
        membership=SimpleNamespace(),
        run=SimpleNamespace(conversation_id=uuid4()),
        tool_call=_call("generate_video", {"prompt": "A kitchen table at dusk"}),
        override_args=None,
    )

    assert result is None


async def test_entity_override_is_reauthorized_and_canonicalized(monkeypatch) -> None:
    original_id = uuid4()
    selected_id = uuid4()
    original = {
        "version": 1,
        "entity_kind": "file",
        "entity_id": str(original_id),
        "label": "Old label",
        "description": None,
        "scope_label": None,
    }
    selected = {**original, "entity_id": str(selected_id), "label": "Browser hint"}
    canonical = {**selected, "label": "Canonical file name"}
    authorize = AsyncMock(return_value=SimpleNamespace())
    resolve = AsyncMock(return_value=[canonical])
    monkeypatch.setattr(
        "services.agents.runtime.entity_references.service.authorize_entity_field",
        authorize,
    )
    monkeypatch.setattr(
        "services.agents.runtime.entity_references.service.resolve_authorized_references",
        resolve,
    )

    run = SimpleNamespace(conversation_id=uuid4())
    result = await validate_and_canonicalize_override_args(
        AsyncMock(),
        actor=SimpleNamespace(),
        workspace=SimpleNamespace(),
        membership=SimpleNamespace(),
        run=run,
        tool_call=_call("read_file", {"file_id": original, "mode": "content"}),
        override_args={"file_id": selected, "mode": "content"},
    )

    assert result == {"file_id": canonical, "mode": "content"}
    authorize.assert_awaited_once()
    assert authorize.await_args.kwargs["run"] is run
    resolve.assert_awaited_once()


async def test_records_override_preserves_the_exact_edited_rows(monkeypatch) -> None:
    monkeypatch.setattr(
        "services.agents.runtime.tools.registry.get_runtime_tool_definition",
        lambda _tool_name: _records_definition(),
    )
    original = [{"text": "old", "match_type": "EXACT"}]
    override = [
        {"text": "new", "match_type": "PHRASE", "tags": None},
        {"text": "numeric marker", "match_type": "EXACT"},
    ]

    result = await validate_and_canonicalize_override_args(
        AsyncMock(),
        actor=SimpleNamespace(),
        workspace=SimpleNamespace(),
        membership=SimpleNamespace(),
        run=SimpleNamespace(conversation_id=uuid4()),
        tool_call=_call("records_write", {"rows": original}),
        override_args={"rows": override},
    )

    assert result == {"rows": override}


@pytest.mark.parametrize(
    ("rows", "error"),
    [
        (
            [{"text": "new", "match_type": "EXACT", "undeclared": "value"}],
            "no undeclared columns",
        ),
        ([{"text": "new", "match_type": "BROAD"}], "allowed options"),
        ([{"text": ["nested"], "match_type": "EXACT"}], "declared format"),
        (
            [{"text": "new", "match_type": "EXACT", "tags": ["valid", 2]}],
            "declared format",
        ),
        (
            [
                {
                    "text": "new",
                    "match_type": "EXACT",
                    "attributes": {"nested": {"value": "invalid"}},
                }
            ],
            "declared format",
        ),
        (
            [{"text": "row", "match_type": "EXACT"}] * (RECORDS_FIELD_MAX_ROWS + 1),
            "cannot contain more than",
        ),
    ],
)
async def test_records_override_rejects_invalid_rows(monkeypatch, rows, error: str) -> None:
    monkeypatch.setattr(
        "services.agents.runtime.tools.registry.get_runtime_tool_definition",
        lambda _tool_name: _records_definition(),
    )

    with pytest.raises(AppValidationError, match=error):
        await validate_and_canonicalize_override_args(
            AsyncMock(),
            actor=SimpleNamespace(),
            workspace=SimpleNamespace(),
            membership=SimpleNamespace(),
            run=SimpleNamespace(conversation_id=uuid4()),
            tool_call=_call(
                "records_write",
                {"rows": [{"text": "old", "match_type": "EXACT"}]},
            ),
            override_args={"rows": rows},
        )


@pytest.mark.parametrize(
    ("rows", "error"),
    [
        ([], "at least 1 row"),
        ([{"match_type": "EXACT"}], "required columns"),
        ([{"text": "   ", "match_type": "EXACT"}], "must not be blank"),
        ([{"text": None, "match_type": "EXACT"}], "declared format"),
    ],
)
async def test_records_override_enforces_declared_completeness(
    monkeypatch, rows, error: str
) -> None:
    monkeypatch.setattr(
        "services.agents.runtime.tools.registry.get_runtime_tool_definition",
        lambda _tool_name: _records_definition(min_rows=1, required_text=True),
    )

    with pytest.raises(AppValidationError, match=error):
        await validate_and_canonicalize_override_args(
            AsyncMock(),
            actor=SimpleNamespace(),
            workspace=SimpleNamespace(),
            membership=SimpleNamespace(),
            run=SimpleNamespace(conversation_id=uuid4()),
            tool_call=_call(
                "records_write",
                {"rows": [{"text": "old", "match_type": "EXACT"}]},
            ),
            override_args={"rows": rows},
        )


async def test_locked_records_override_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(
        "services.agents.runtime.tools.registry.get_runtime_tool_definition",
        lambda _tool_name: _records_definition(editable=False),
    )

    with pytest.raises(AppValidationError, match="not editable"):
        await validate_and_canonicalize_override_args(
            AsyncMock(),
            actor=SimpleNamespace(),
            workspace=SimpleNamespace(),
            membership=SimpleNamespace(),
            run=SimpleNamespace(conversation_id=uuid4()),
            tool_call=_call(
                "records_write",
                {"rows": [{"text": "old", "match_type": "EXACT"}]},
            ),
            override_args={"rows": [{"text": "new", "match_type": "PHRASE"}]},
        )


def _scalar_tool(value: str | bool | None = None) -> str:
    return str(value)


@pytest.fixture
def scalar_definition(monkeypatch):
    def configure(format, *, secondary=False):
        definition = RuntimeToolDefinition(
            name="scalar_write",
            function=_scalar_tool,
            description="Review a scalar.",
            presentation=ToolPresentation(
                arg_fields=(
                    ToolFieldPresentation(
                        key="value",
                        label="Value",
                        format=format,
                        editable=True,
                        secondary=secondary,
                    ),
                )
            ),
        )
        monkeypatch.setattr(
            "services.agents.runtime.tools.registry.get_runtime_tool_definition",
            lambda _name: definition,
        )

    return configure


@pytest.mark.parametrize(
    "format,value,edited",
    [
        ("datetime", "2026-09-08T09:30+01:00", True),
        ("datetime", "2026-02-30T09:30", False),
        ("datetime", "2026-09-08T24:00", True),
        ("datetime", "2026-09-08T09:30:60", True),
        ("datetime", "2026-09-08T09:30:00.123", True),
        ("datetime", "2026-09-08 09:30", True),
        ("datetime", "2026-09-08", True),
        ("datetime", "2026-09-08T09:30\n", True),
        ("datetime", 123, True),
        ("datetime", None, True),
        ("boolean", "true", True),
        ("boolean", 1, True),
        ("boolean", None, False),
    ],
)
async def test_scalar_approval_rejects_malformed_effective_values(
    scalar_definition, format, value, edited
):
    scalar_definition(format)
    error = (
        "Date and time must be in the form YYYY-MM-DDTHH:MM"
        if format == "datetime"
        else "This field must be on or off"
    )
    with pytest.raises(AppValidationError, match=error) as exc_info:
        await validate_and_canonicalize_override_args(
            AsyncMock(),
            actor=SimpleNamespace(),
            workspace=SimpleNamespace(),
            membership=SimpleNamespace(),
            run=SimpleNamespace(),
            tool_call=_call("scalar_write", {"value": value}),
            override_args={"value": value} if edited else None,
        )
    assert exc_info.value.field == "value"


class _Card(BaseModel):
    headline: str = Field(max_length=10)


class _Cards(BaseModel):
    cards: list[_Card] = Field(min_length=1)


def _cards_tool(cards: list[_Card]) -> str:
    return "ok"


async def test_structured_override_is_checked_by_the_tools_input_model(monkeypatch) -> None:
    definition = RuntimeToolDefinition(
        name="cards_write",
        function=_cards_tool,
        description="Write nested cards.",
        approval_input_model=_Cards,
        presentation=ToolPresentation(
            arg_fields=(
                ToolFieldPresentation(
                    key="cards", label="Cards", format="structured", editable=True
                ),
            )
        ),
    )
    monkeypatch.setattr(
        "services.agents.runtime.tools.registry.get_runtime_tool_definition",
        lambda _tool_name: definition,
    )

    async def override(cards):
        return await validate_and_canonicalize_override_args(
            AsyncMock(),
            actor=SimpleNamespace(),
            workspace=SimpleNamespace(),
            membership=SimpleNamespace(),
            run=SimpleNamespace(conversation_id=uuid4()),
            tool_call=_call("cards_write", {"cards": [{"headline": "Old"}]}),
            override_args={"cards": cards},
        )

    assert await override([{"headline": "New"}]) == {"cards": [{"headline": "New"}]}
    with pytest.raises(AppValidationError, match="Check the changed details"):
        await override([{"headline": "A headline that is far too long"}])
