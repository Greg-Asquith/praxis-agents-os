# apps/api/tests/services/ai_usage/test_helper_lifecycle.py

"""Shared helper lifecycle tests."""

from uuid import uuid4

import pytest
from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.usage import RequestUsage, RunUsage

from services.ai_usage import utils as ai_usage_utils
from services.ai_usage.domain import AIUsageEventData
from services.ai_usage.run_metered_helper import HelperUsage, run_metered_helper, run_tiered_helper

pytestmark = pytest.mark.asyncio


def _event() -> AIUsageEventData:
    return AIUsageEventData(
        workspace_id=uuid4(),
        provider="test",
        model="metered-test",
        purpose="conversation_naming",
    )


async def test_helper_records_one_logical_invocation(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded: list[AIUsageEventData] = []

    async def record(event: AIUsageEventData) -> bool:
        recorded.append(event)
        return True

    async def call(usage: RunUsage) -> str:
        usage.requests = 2
        usage.input_tokens = 11
        usage.cache_read_tokens = 3
        usage.cache_write_tokens = 4
        usage.output_tokens = 5
        return "ok"

    monkeypatch.setattr(
        "services.ai_usage.run_metered_helper.record_ai_usage_durable",
        record,
    )
    assert await run_metered_helper(_event(), call) == "ok"
    assert len(recorded) == 1
    assert recorded[0].requests == 2
    assert recorded[0].cache_write_tokens == 4


async def test_helper_records_partial_usage_and_preserves_primary_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded: list[AIUsageEventData] = []

    async def record(event: AIUsageEventData) -> bool:
        recorded.append(event)
        return False

    async def call(usage: RunUsage) -> str:
        usage.requests = 1
        usage.input_tokens = 7
        raise LookupError("primary failure")

    monkeypatch.setattr(
        "services.ai_usage.run_metered_helper.record_ai_usage_durable",
        record,
    )
    with pytest.raises(LookupError, match="primary failure"):
        await run_metered_helper(_event(), call)
    assert recorded[0].input_tokens == 7


async def test_tiered_helper_records_responses_over_the_threshold_as_a_long_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded: list[AIUsageEventData] = []

    async def record(event: AIUsageEventData) -> bool:
        recorded.append(event)
        return True

    monkeypatch.setattr("services.ai_usage.run_metered_helper.record_ai_usage_durable", record)
    monkeypatch.setattr(ai_usage_utils, "long_context_threshold", lambda *_args: 100)

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        prompt = messages[-1].parts[-1].content
        return ModelResponse(
            parts=[TextPart("ok")],
            usage=RequestUsage(input_tokens=int(prompt), output_tokens=5),
        )

    agent = Agent(FunctionModel(respond))

    async def call(metered: HelperUsage) -> None:
        # The threshold is "over", so a prompt of exactly 100 tokens is standard.
        for prompt in ("100", "101"):
            await agent.run(prompt, usage=metered.usage, capabilities=[metered.capability])

    await run_tiered_helper(_event(), call, region="eu")

    by_tier = {
        row.details["context_tier"]: (row.input_tokens, row.output_tokens, row.requests)
        for row in recorded
    }
    assert by_tier == {"standard": (100, 5, 1), "long": (101, 5, 1)}
    assert {row.details["region"] for row in recorded} == {"eu"}
