# apps/api/tests/services/artifacts/test_input_types.py

"""An input takes the type of the tool argument it fills, and lands only where nothing is set."""

from services.artifacts.widgets.input_types import (
    ArtifactActionInput,
    input_type_at,
    place_inputs,
)

_SCHEMA = {
    "type": "object",
    "properties": {
        "query": {"type": "string"},
        "limit": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "since": {"type": "string", "format": "date"},
        "status": {"$ref": "#/$defs/Status"},
        "to": {"type": "array", "items": {"type": "string"}},
        "changes": {"type": "array", "items": {"$ref": "#/$defs/Change"}},
    },
    "$defs": {
        "Status": {"enum": ["ENABLED", "PAUSED"], "type": "string"},
        "Change": {
            "type": "object",
            "properties": {"status": {"$ref": "#/$defs/Status"}, "paused": {"type": "boolean"}},
        },
    },
}


def _input(name: str, kind: str = "text", options=(), example="x") -> ArtifactActionInput:
    return ArtifactActionInput(
        name=name, label="X", type=kind, options=list(options), example=example
    )


def test_an_input_takes_the_type_of_the_one_plain_value_it_fills() -> None:
    found = {
        name: input_type_at(_SCHEMA, name)
        for name in ("query", "limit", "since", "status", "to.0", "changes.0.paused")
    }

    assert found == {
        "query": ("text", []),
        "limit": ("whole_number", []),
        "since": ("date", []),
        "status": ("choice", ["ENABLED", "PAUSED"]),
        "to.0": ("text", []),
        "changes.0.paused": ("yes_no", []),
    }
    # A list, an object, and an argument the tool doesn't have are not one plain value.
    assert [input_type_at(_SCHEMA, name) for name in ("to", "changes.0", "missing", "query.0")] == [
        None
    ] * 4


def test_an_input_refuses_a_value_of_another_type() -> None:
    def accepts(kind: str, value, options=()) -> bool:
        return _input("x", kind, options).accepts(value)

    assert accepts("whole_number", 3) and not accepts("whole_number", 3.5)
    # A yes or no is never a number, and text is never either.
    assert not accepts("whole_number", True) and not accepts("number", "3")
    assert not accepts("number", float("inf"))
    assert accepts("yes_no", False) and not accepts("yes_no", 0)
    assert accepts("choice", "PAUSED", ["ENABLED", "PAUSED"])
    assert not accepts("choice", "REMOVED", ["ENABLED", "PAUSED"])
    assert accepts("date", "2026-12-20") and not accepts("date", "20 December")
    assert not accepts("text", 5) and not accepts("text", "")


def test_a_value_never_replaces_an_argument_the_version_fixed() -> None:
    fixed = {"query": "renewal", "to": ["dana@example.com"], "filter": {"status": "ENABLED"}}

    placed = place_inputs(
        fixed,
        [_input("to.1"), _input("filter.owner")],
        {"to.1": "kai@example.com", "filter.owner": "lee"},
    )

    assert placed == {
        "query": "renewal",
        "to": ["dana@example.com", "kai@example.com"],
        "filter": {"status": "ENABLED", "owner": "lee"},
    }
    assert fixed["to"] == ["dana@example.com"]
    for name in ("query", "to.0", "filter.status", "query.extra", "to.3"):
        assert place_inputs(fixed, [_input(name)], {name: "other"}) is None
    # Exactly the declared names, no fewer and no more.
    assert place_inputs({}, [_input("query")], {}) is None
    assert place_inputs({}, [_input("query")], {"query": "a", "limit": "b"}) is None
