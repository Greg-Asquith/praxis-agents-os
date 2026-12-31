# apps/api/services/artifacts/widgets/input_types.py

"""The values an Artifact passes on each call, typed from the tool's own argument schema.

Implements "Lookups" in docs/architecture/artifacts-that-use-tools.md.
"""

import copy
import math
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr

from core.exceptions.general import AppValidationError

MAX_SOURCE_INPUTS = 6
MAX_INPUT_OPTIONS = 50
MAX_INPUT_TEXT_CHARS = 4_000
# A top-level argument, or a dotted path into one, such as filters.0.value.
INPUT_NAME_PATTERN = r"^[A-Za-z_][A-Za-z0-9_]*(\.(\d{1,2}|[A-Za-z_][A-Za-z0-9_]*)){0,5}$"

# One plain value for one tool argument.
InputValue = StrictStr | StrictBool | StrictInt | StrictFloat
ArtifactInputType = Literal["text", "number", "whole_number", "yes_no", "choice", "date"]

_PLAIN: dict[str, ArtifactInputType] = {
    "string": "text",
    "integer": "whole_number",
    "number": "number",
    "boolean": "yes_no",
}


class ArtifactActionInput(BaseModel):
    """One tool argument that an Artifact fills in on each call."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(max_length=96, pattern=INPUT_NAME_PATTERN)
    label: str = Field(min_length=1, max_length=40)
    # Read from the tool's own argument when the version is saved. An agent never sets it.
    type: ArtifactInputType = "text"
    # The values a choice takes.
    options: list[str] = Field(default_factory=list, max_length=MAX_INPUT_OPTIONS)
    # What the check before saving reads with. The form shows it as a hint.
    example: InputValue

    def accepts(self, value: Any) -> bool:
        """Checks whether a value from an Artifact is one this input takes."""
        if self.type == "yes_no":
            return isinstance(value, bool)
        if isinstance(value, bool):
            return False
        if self.type == "whole_number":
            return isinstance(value, int)
        if self.type == "number":
            return isinstance(value, int | float) and math.isfinite(value)
        if not isinstance(value, str) or not 0 < len(value) <= MAX_INPUT_TEXT_CHARS:
            return False
        if self.type == "choice":
            return value in self.options
        if self.type == "date":
            try:
                date.fromisoformat(value)
            except ValueError:
                return False
            return len(value) == 10
        return True


def _set_at(target: Any, path: list[str], value: Any) -> bool:
    """Sets a value that no argument holds yet. Returns false when the path is taken."""
    for index, part in enumerate(path):
        last = index == len(path) - 1
        fresh: Any = value if last else ([] if path[index + 1].isdigit() else {})
        if part.isdigit() and isinstance(target, list):
            position = int(part)
            if position == len(target):
                target.append(fresh)
            elif last or position > len(target):
                return False
            target = target[position]
        elif not part.isdigit() and isinstance(target, dict):
            if part not in target:
                target[part] = fresh
            elif last:
                return False
            target = target[part]
        else:
            return False
    return True


def place_inputs(
    args: dict[str, Any], inputs: list[ArtifactActionInput], values: dict[str, Any]
) -> dict[str, Any] | None:
    """Returns the fixed arguments with one value set for each input.

    Returns None unless the values are exactly the declared inputs, each of its own type, and
    each lands where the fixed arguments hold nothing.
    """
    if values.keys() != {item.name for item in inputs}:
        return None
    placed = copy.deepcopy(args)
    # In declared order, so filters.0 is placed before filters.1.
    for item in inputs:
        value = values[item.name]
        if not item.accepts(value) or not _set_at(placed, item.name.split("."), value):
            return None
    return placed


def example_args(args: dict[str, Any], inputs: list[ArtifactActionInput]) -> dict[str, Any]:
    """Returns the fixed arguments with each input's example in place.

    Raises:
        AppValidationError: When two inputs share a name, or an example doesn't fit.
    """
    # Not a ValueError, so the agent reads this message and nothing around it.
    if len({item.name for item in inputs}) != len(inputs):
        raise AppValidationError("Give each input its own name.")
    placed = place_inputs(args, inputs, {item.name: item.example for item in inputs})
    if placed is None:
        raise AppValidationError(
            "Leave each input out of args, and give it an example of its own type. An input "
            "in a list comes straight after the last item that args sets."
        )
    return placed


def _resolved(schema: Any, root: dict[str, Any]) -> list[dict[str, Any]]:
    """Returns the schemas a value may match, with references followed and null left out."""
    if not isinstance(schema, dict):
        return []
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/$defs/"):
        return _resolved(root.get("$defs", {}).get(ref.removeprefix("#/$defs/")), root)
    branches = schema.get("anyOf") or schema.get("oneOf")
    if isinstance(branches, list):
        return [found for branch in branches for found in _resolved(branch, root)]
    if isinstance(schema.get("allOf"), list) and len(schema["allOf"]) == 1:
        return _resolved(schema["allOf"][0], root)
    return [] if schema.get("type") == "null" else [schema]


def _step(schema: dict[str, Any], part: str) -> Any:
    if part.isdigit():
        if schema.get("type") != "array":
            return None
        prefix = schema.get("prefixItems")
        if isinstance(prefix, list) and int(part) < len(prefix):
            return prefix[int(part)]
        return schema.get("items")
    if schema.get("type") != "object":
        return None
    properties = schema.get("properties")
    if isinstance(properties, dict) and part in properties:
        return properties[part]
    extra = schema.get("additionalProperties")
    return extra if isinstance(extra, dict) else None


def input_type_at(
    tool_schema: dict[str, Any], name: str
) -> tuple[ArtifactInputType, list[str]] | None:
    """Returns the type of the argument at a dotted path, and its values when it is a choice.

    Returns None when the tool has no argument there, or the argument isn't one plain value.
    """
    found = [tool_schema]
    for part in name.split("."):
        found = [
            schema for current in found for schema in _resolved(_step(current, part), tool_schema)
        ]
    if not found:
        return None
    kinds: set[ArtifactInputType] = set()
    options: list[str] = []
    for schema in found:
        values = schema.get("enum", [schema["const"]] if "const" in schema else None)
        if values is not None:
            if not all(isinstance(value, str) for value in values):
                return None
            kinds.add("choice")
            options += [value for value in values if value not in options]
        elif schema.get("type") == "string" and schema.get("format") == "date":
            kinds.add("date")
        elif schema.get("type") in _PLAIN:
            kinds.add(_PLAIN[schema["type"]])
        else:
            return None
    if kinds == {"choice"} and len(options) <= MAX_INPUT_OPTIONS:
        return "choice", options
    if len(kinds) == 1 and "choice" not in kinds:
        return kinds.pop(), []
    if kinds == {"whole_number", "number"}:
        return "number", []
    # An argument that takes text among other things is asked for as text. The tool checks it.
    return ("text", []) if kinds & {"text", "date", "choice"} else None
