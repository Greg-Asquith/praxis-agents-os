# apps/api/tests/services/agents/runtime/test_result_bounds.py

"""Unit tests for dispatch-level tool-result bounds."""

from uuid import uuid4

import pytest
from pydantic import BaseModel
from pydantic_ai import ToolReturn
from pydantic_ai.messages import BinaryContent

from services.agents.runtime.dispatch import (
    OutputContractError,
    prepare_public_result,
    truncate_result,
    validate_output,
)
from services.agents.runtime.tools.contract import RuntimeToolDefinition
from utils.json_safe import REDACTED_VALUE


class StructuredOutput(BaseModel):
    content: str


class PublicOutput(BaseModel):
    rows: list[dict[str, str]]


def _definition(**overrides) -> RuntimeToolDefinition:
    values = {
        "name": "bounded_result",
        "function": lambda: None,
        "description": "Return content for result-bound tests.",
    }
    values.update(overrides)
    return RuntimeToolDefinition(**values)


def test_over_limit_string_keeps_head_tail_and_exact_marker() -> None:
    result = "a" * 80 + "b" * 20 + "c" * 20

    bounded, size = truncate_result(_definition(), result, default_limit=100)

    assert isinstance(bounded, str)
    assert bounded.startswith("a" * 80)
    assert bounded.endswith("c" * 20)
    assert "20 characters (~5 tokens) elided" in bounded
    assert "narrower arguments, pagination, or an offset" in bounded
    assert len(bounded) <= 100 + 200
    assert size.chars == len(bounded)
    assert size.truncated is True
    assert size.original_chars == 120
    assert size.oversized is True


def test_structured_and_declared_outputs_are_measured_but_never_cut() -> None:
    mapping = {"content": "x" * 100}
    rich = ToolReturn(return_value="x" * 100)
    declared_string = "x" * 100

    mapping_result, mapping_size = truncate_result(_definition(), mapping, default_limit=10)
    rich_result, rich_size = truncate_result(_definition(), rich, default_limit=10)
    declared_result, declared_size = truncate_result(
        _definition(output_model=StructuredOutput),
        declared_string,
        default_limit=10,
    )

    assert mapping_result is mapping
    assert mapping_size.oversized is True
    assert mapping_size.truncated is False
    assert rich_result is rich
    assert rich_size.oversized is True
    assert rich_size.truncated is False
    assert declared_result is declared_string
    assert declared_size.oversized is True
    assert declared_size.truncated is False


def test_public_result_is_json_safe_redacted_validated_and_measured() -> None:
    result = ToolReturn(
        return_value={"rows": []},
        metadata={"public_result": {"rows": [{"id": uuid4(), "api_token": "must-not-persist"}]}},
    )

    chars = prepare_public_result(
        _definition(output_model=PublicOutput, max_public_result_chars=1_000),
        result,
    )

    row = result.metadata["public_result"]["rows"][0]
    assert isinstance(row["id"], str)
    assert row["api_token"] == REDACTED_VALUE
    assert chars is not None and chars > 0


@pytest.mark.parametrize("max_public_result_chars", [None, 10])
def test_public_result_requires_an_explicit_sufficient_bound(
    max_public_result_chars: int | None,
) -> None:
    result = ToolReturn(
        return_value={"rows": []},
        metadata={"public_result": {"rows": [{"content": "x" * 100}]}},
    )

    with pytest.raises(OutputContractError):
        prepare_public_result(
            _definition(max_public_result_chars=max_public_result_chars),
            result,
        )


def test_declared_output_with_images_validates_its_one_structured_item() -> None:
    definition = _definition(output_model=PublicOutput)
    image = BinaryContent(data=b"png", media_type="image/png")

    validate_output(definition, [{"rows": []}, image])
    with pytest.raises(OutputContractError):
        validate_output(definition, [{"rows": "not rows"}, image])
    with pytest.raises(OutputContractError):
        validate_output(definition, [{"rows": []}, {"rows": []}, image])
