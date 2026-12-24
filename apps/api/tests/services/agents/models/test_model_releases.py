# apps/api/tests/services/agents/models/test_model_releases.py

"""Checks release-specific requests through the installed SDKs without network I/O."""

import json

import httpx2 as httpx
import pytest
from anthropic import AsyncAnthropicVertex
from pydantic import BaseModel, SecretStr
from pydantic_ai import Agent, NativeOutput, UserError, models
from pydantic_ai.messages import ModelRequest, UserPromptPart
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.models.anthropic import AnthropicStaleThinkingBlockWarning
from pydantic_ai.tools import ToolDefinition

from core.settings import settings
from services.agents.models import factory
from services.agents.models.resolution import resolve_catalog_model
from tests.support.anthropic import anthropic_message_response
from tests.support.google_native import mock_google_native


@pytest.mark.parametrize(
    ("model_id", "vertex", "thinking", "level"),
    [
        ("gemini-helium", False, False, "MINIMAL"),
        ("gemini-helium", False, "xhigh", "XHIGH"),
        ("gemini-4-hydrogen", False, "minimal", "LOW"),
        ("gemini-4-carbon", True, False, "LOW"),
        ("gemini-4-neon", True, "minimal", "LOW"),
    ],
)
async def test_gemini_4_tool_loop_preserves_signatures_and_supported_thinking(
    monkeypatch, model_id, vertex, thinking, level
):
    monkeypatch.setattr(settings, "GOOGLE_API_KEY", SecretStr("test-key"))
    monkeypatch.setattr(settings, "GOOGLE_VERTEX_PROJECT", "test-project")
    monkeypatch.setattr(settings, "GOOGLE_VERTEX_LOCATION", "auto")
    tool_calls = []
    bodies = []

    class Answer(BaseModel):
        answer: str

    def lookup() -> str:
        tool_calls.append("lookup")
        return "Record found"

    def respond(request):
        bodies.append(json.loads(request.content))
        parts = (
            [
                {
                    "functionCall": {"id": "lookup-1", "name": "lookup", "args": {}},
                    "thoughtSignature": "c2lnbmVk",
                }
            ]
            if len(bodies) == 1
            else [{"text": '{"answer":"Record found"}'}]
        )
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"role": "model", "parts": parts}, "finishReason": "STOP"}
                ],
                "usageMetadata": {
                    "promptTokenCount": 10,
                    "cachedContentTokenCount": 2,
                    "candidatesTokenCount": 5,
                    "thoughtsTokenCount": 7,
                    "totalTokenCount": 22,
                },
                "modelVersion": model_id,
            },
        )

    async with mock_google_native(monkeypatch, respond, vertex=vertex) as requests:
        model = factory.build_model(
            resolve_catalog_model("google", model_id, settings_overrides={"thinking": thinking})
        )
        result = await Agent(model, tools=[lookup], output_type=NativeOutput(Answer)).run(
            "Look up the record."
        )

    assert result.output.answer == "Record found"
    assert tool_calls == ["lookup"]
    assert result.usage.input_tokens == 20
    assert result.usage.cache_read_tokens == 4
    assert result.usage.output_tokens == 24
    request = requests[0]
    assert request.url.path.endswith(f"/models/{model_id}:generateContent")
    if vertex:
        assert request.url.host == "aiplatform.eu.rep.googleapis.com"
        assert "/projects/test-project/locations/eu/" in request.url.path
        assert request.headers["authorization"] == "Bearer test-adc"
        assert "x-goog-api-key" not in request.headers
    else:
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.headers["x-goog-api-key"] == "test-key"
    config = bodies[0]["generationConfig"]
    assert config.get("thinkingConfig", {}).get("thinking_level") == level
    assert "thinking_budget" not in config.get("thinkingConfig", {})
    assert config["responseMimeType"] == "application/json"
    assert bodies[1]["contents"][1]["parts"][0]["thoughtSignature"] == "c2lnbmVk"
    assert bodies[1]["contents"][2]["parts"][0]["functionResponse"] == {
        "id": "lookup-1",
        "name": "lookup",
        "response": {"return_value": "Record found"},
    }


@pytest.mark.parametrize(
    "thinking,effort", [(None, None), (False, "none"), ("minimal", "low"), ("high", "high")]
)
async def test_gpt_6_responses_reasoning_and_tools(monkeypatch, thinking, effort):
    model_id = "gpt-6.1-terra"
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", True)
    monkeypatch.setattr(settings, "OPENAI_API_KEY", SecretStr("test-key"))
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "id": "resp_release",
                "object": "response",
                "created_at": 1,
                "model": model_id,
                "status": "completed",
                "output": [],
                "usage": {"input_tokens": 3, "output_tokens": 2, "total_tokens": 5},
            },
        )

    overrides = {"thinking": thinking} if thinking is not None else {}
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(factory, "retrying_http_client", lambda: client)
        model = factory.build_model(
            resolve_catalog_model("openai", model_id, settings_overrides=overrides)
        )
        result = await model.request(
            [ModelRequest(parts=[UserPromptPart("Use the lookup tool.")])],
            None,
            ModelRequestParameters(
                function_tools=[
                    ToolDefinition(
                        name="lookup", parameters_json_schema={"type": "object", "properties": {}}
                    )
                ]
            ),
        )
        assert model.profile["thinking_enabled_by_default"] is True
        assert model.profile["openai_supports_phase"] is True

    [request] = requests
    body = json.loads(request.content)
    assert request.url.path == "/v1/responses"
    assert body["model"] == model_id
    assert body["reasoning"].get("effort") == effort
    assert body["reasoning"]["context"] == "all_turns"
    assert "reasoning.encrypted_content" in body["include"]
    assert body["tools"][0]["name"] == "lookup"
    assert result.usage.input_tokens == 3


@pytest.mark.parametrize("model_id", ["gpt-6.1-sol", "gpt-6.2-astra", "gpt-6.3-astra"])
async def test_always_on_gpt_sends_lowest_effort_when_thinking_is_disabled(monkeypatch, model_id):
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", True)
    monkeypatch.setattr(settings, "OPENAI_API_KEY", SecretStr("test-key"))
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "resp_release",
                "object": "response",
                "created_at": 1,
                "model": model_id,
                "status": "completed",
                "output": [],
                "usage": {"input_tokens": 3, "output_tokens": 2, "total_tokens": 5},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(factory, "retrying_http_client", lambda: client)
        model = factory.build_model(
            resolve_catalog_model("openai", model_id, settings_overrides={"thinking": False})
        )
        assert model.profile["openai_supports_phase"] is True
        assert model.profile["openai_supports_prompt_cache_breakpoints"] is True
        await model.request(
            [ModelRequest(parts=[UserPromptPart("Summarise.")])], None, ModelRequestParameters()
        )

    [body] = requests
    assert body["reasoning"] == {"effort": "low", "context": "all_turns"}


@pytest.fixture(params=[False, True], ids=["direct", "vertex"])
def fable_transport(request, monkeypatch):
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", True)
    monkeypatch.setattr(settings, "ANTHROPIC_VERTEX_AI", request.param)
    monkeypatch.setattr(settings, "ANTHROPIC_VERTEX_MODELS", ["claude-fable-5-2"])
    monkeypatch.setattr(settings, "GOOGLE_VERTEX_PROJECT", "test-project")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", SecretStr("test-key"))
    return request.param


async def test_fable_tool_loop_preserves_thinking_and_recovers_binding(
    monkeypatch, fable_transport
):
    requests = []
    tool_calls = []
    thinking = {"type": "thinking", "thinking": "Checking the record.", "signature": "signed-block"}

    def lookup() -> str:
        tool_calls.append("lookup")
        return "Record found"

    def respond(request):
        requests.append(json.loads(request.content))
        if len(requests) == 2:
            return httpx.Response(
                400,
                json={
                    "type": "error",
                    "error": {
                        "type": "invalid_request_error",
                        "message": "The block is bound to a different conversation",
                    },
                },
            )
        content = (
            [thinking, {"type": "tool_use", "id": "lookup-1", "name": "lookup", "input": {}}]
            if len(requests) == 1
            else [{"type": "text", "text": "Record found"}]
        )
        return httpx.Response(
            200,
            json={
                "id": f"msg_{len(requests)}",
                "type": "message",
                "role": "assistant",
                "model": "claude-fable-5-2",
                "content": content,
                "stop_reason": "tool_use" if len(requests) == 1 else "end_turn",
                "usage": {"input_tokens": 3, "output_tokens": 2},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(factory, "retrying_http_client", lambda: client)
        vertex = AsyncAnthropicVertex(
            project_id="test-project",
            region="global",
            access_token="test-token",  # noqa: S106 - offline fixture
            http_client=client,
        )
        monkeypatch.setattr(factory, "get_anthropic_vertex_client", lambda: vertex)
        model = factory.build_model(
            resolve_catalog_model(
                "anthropic", "claude-fable-5-2", settings_overrides={"max_tokens": 1024}
            )
        )
        with pytest.warns(
            AnthropicStaleThinkingBlockWarning, match="rejected a replayed thinking block"
        ):
            result = await Agent(model, tools=[lookup]).run("Look up the record.")

    assert result.output == "Record found"
    assert tool_calls == ["lookup"]
    assert len(requests) == 3
    assert requests[0]["tool_choice"]["type"] == "auto"
    assert requests[1]["messages"][1]["content"][0] == thinking
    assert requests[2]["messages"] == requests[1]["messages"]
    assert requests[2]["thinking"]["block_binding"]["prefix_mismatch_behavior"] == "drop_block"


@pytest.mark.parametrize(
    ("model_id", "speed"), [("claude-fable-5-2", "fast"), ("claude-opus-5-6", None)]
)
async def test_claude_structured_output_avoids_forcing_tools(monkeypatch, model_id, speed):
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", True)
    monkeypatch.setattr(settings, "ANTHROPIC_VERTEX_AI", False)
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", SecretStr("test-key"))
    bodies = []

    class Answer(BaseModel):
        answer: str

    def lookup() -> str:
        return "Record found"

    def respond(request):
        bodies.append(json.loads(request.content))
        return anthropic_message_response(
            request,
            {
                "id": "msg_release",
                "type": "message",
                "role": "assistant",
                "model": model_id,
                "content": [{"type": "text", "text": '{"answer":"Record found"}'}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 3, "output_tokens": 2},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(factory, "retrying_http_client", lambda: client)
        model = factory.build_model(
            resolve_catalog_model(
                "anthropic",
                model_id,
                settings_overrides={
                    "max_tokens": 1024,
                    "thinking": False,
                    "anthropic_speed": "fast",
                },
            )
        )
        agent = Agent(model, tools=[lookup], output_type=Answer)
        result = await agent.run("Summarise the record.")
        with pytest.raises(UserError, match="tool_choice"):
            await agent.run("Summarise the record.", model_settings={"tool_choice": "required"})

    assert result.output.answer == "Record found"
    [body] = bodies
    assert body["model"] == model_id
    assert body.get("speed") == speed
    assert body["thinking"] == {"type": "adaptive", "display": "summarized"}
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body.get("tool_choice", {}).get("type") not in {"any", "tool"}


async def test_haiku_5_5_sends_adaptive_effort_without_sampling(monkeypatch):
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", True)
    monkeypatch.setattr(settings, "ANTHROPIC_VERTEX_AI", False)
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", SecretStr("test-key"))
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return anthropic_message_response(
            request,
            {
                "id": "msg_haiku",
                "type": "message",
                "role": "assistant",
                "model": "claude-haiku-5-5",
                "content": [{"type": "text", "text": "Done"}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 3, "output_tokens": 2},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(factory, "retrying_http_client", lambda: client)
        model = factory.build_model(
            resolve_catalog_model(
                "anthropic",
                "claude-haiku-5-5",
                settings_overrides={"thinking": "low", "temperature": 0},
            )
        )
        with pytest.warns(UserWarning, match="Sampling parameters"):
            await model.request(
                [ModelRequest(parts=[UserPromptPart("Classify.")])], None, ModelRequestParameters()
            )

    [body] = requests
    assert body["thinking"]["type"] == "adaptive"
    assert "budget_tokens" not in body["thinking"]
    assert body["output_config"]["effort"] == "low"
    assert "temperature" not in body


@pytest.mark.parametrize("model_id", ["muse-wonder-1.0", "muse-ember-1.1"])
async def test_direct_meta_uses_api_meta_ai_responses_with_api_key(monkeypatch, model_id):
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", True)
    monkeypatch.setattr(settings, "META_AI_API_KEY", SecretStr("meta-direct-key"))
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "id": "resp_meta",
                "object": "response",
                "created_at": 1,
                "model": model_id,
                "status": "completed",
                "output": [
                    {
                        "id": "msg_1",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [{"type": "output_text", "text": "Done", "annotations": []}],
                    }
                ],
                "usage": {"input_tokens": 5, "output_tokens": 2, "total_tokens": 7},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(factory, "retrying_http_client", lambda: client)
        model = factory.build_model(
            resolve_catalog_model("meta", model_id, settings_overrides={"thinking": False})
        )
        assert model.profile["openai_supports_phase"] is True
        await model.request(
            [ModelRequest(parts=[UserPromptPart("Summarise.")])], None, ModelRequestParameters()
        )

    [request] = requests
    body = json.loads(request.content)
    assert str(request.url) == "https://api.meta.ai/v1/responses"
    assert request.headers["Authorization"] == "Bearer meta-direct-key"
    assert body["model"] == model_id
    assert body["reasoning"]["effort"] == "minimal"
