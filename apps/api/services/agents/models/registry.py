# apps/api/services/agents/models/registry.py

"""Defines selectable models and their provider capabilities.

Per-agent selections live on Agent rows. Follow the model lifecycle process in
``docs/implementation/model-providers.md`` when changing the catalogue.
"""

from services.agents.models.domain import (
    GEMINI_DECISION_MODEL,
    PROVIDER_ANTHROPIC,
    PROVIDER_GOOGLE,
    PROVIDER_META,
    PROVIDER_MISTRAL,
    PROVIDER_OPENAI,
    PROVIDER_XAI,
    ModelConfigurationError,
    ModelInfo,
)

_CATALOG: tuple[ModelInfo, ...] = (
    # OpenAI (reasoning + vision)
    # https://developers.openai.com/api/docs/models/gpt-6.3-astra
    ModelInfo(
        provider=PROVIDER_OPENAI,
        model="gpt-6.3-astra",
        display_name="GPT-6.3 Astra",
        context_window=1_050_000,
        model_type="max",
        supports_thinking=True,
        supports_vision=True,
    ),
    # https://developers.openai.com/api/docs/models/gpt-6.2-astra
    ModelInfo(
        provider=PROVIDER_OPENAI,
        model="gpt-6.2-astra",
        display_name="GPT-6.2 Astra",
        context_window=1_050_000,
        model_type="max",
        supports_thinking=True,
        supports_vision=True,
    ),
    # https://developers.openai.com/api/docs/models/gpt-6-astra
    ModelInfo(
        provider=PROVIDER_OPENAI,
        model="gpt-6-astra",
        display_name="GPT-6 Astra",
        context_window=1_050_000,
        model_type="max",
        chars_per_token=4.0,
        supports_thinking=True,
        supports_vision=True,
    ),
    # https://developers.openai.com/api/docs/models/gpt-6.2-sol
    ModelInfo(
        provider=PROVIDER_OPENAI,
        model="gpt-6.2-sol",
        display_name="GPT-6.2 Sol",
        context_window=1_050_000,
        model_type="powerful",
        supports_thinking=True,
        supports_vision=True,
    ),
    # https://developers.openai.com/api/docs/models/gpt-6.1-sol
    ModelInfo(
        provider=PROVIDER_OPENAI,
        model="gpt-6.1-sol",
        display_name="GPT-6.1 Sol",
        context_window=1_050_000,
        model_type="powerful",
        supports_thinking=True,
        supports_vision=True,
    ),
    ModelInfo(
        provider=PROVIDER_OPENAI,
        model="gpt-6-sol",
        display_name="GPT-6 Sol",
        context_window=1_050_000,
        model_type="powerful",
        supports_thinking=True,
        supports_vision=True,
    ),
    ModelInfo(
        provider=PROVIDER_OPENAI,
        model="gpt-6-luna",
        display_name="GPT-6 Luna",
        context_window=1_050_000,
        model_type="standard",
        supports_thinking=True,
        supports_vision=True,
    ),
    # https://developers.openai.com/api/docs/models/gpt-6.1-terra
    ModelInfo(
        provider=PROVIDER_OPENAI,
        model="gpt-6.1-terra",
        display_name="GPT-6.1 Terra",
        context_window=1_050_000,
        model_type="standard",
        supports_thinking=True,
        supports_vision=True,
    ),
    # https://platform.claude.com/docs/en/models/fable-5-2/overview (2026-11-11).
    ModelInfo(
        provider=PROVIDER_ANTHROPIC,
        model="claude-fable-5-2",
        vertex_model="claude-fable-5-2",
        display_name="Claude Fable 5.2",
        context_window=1_000_000,
        model_type="max",
        chars_per_token=3.0,
        supports_thinking=True,
        supports_vision=True,
        default_settings={"anthropic_thinking": {"type": "adaptive", "display": "summarized"}},
    ),
    # Model Garden: Claude Fable 5.1 on Google Cloud.
    ModelInfo(
        provider=PROVIDER_ANTHROPIC,
        model="claude-fable-5-1",
        vertex_model="claude-fable-5-1",
        display_name="Claude Fable 5.1",
        context_window=1_000_000,
        model_type="max",
        chars_per_token=3.0,
        supports_thinking=True,
        supports_vision=True,
    ),
    # Model Garden: Claude Fable 5 on Google Cloud.
    ModelInfo(
        provider=PROVIDER_ANTHROPIC,
        model="claude-fable-5",
        vertex_model="claude-fable-5",
        display_name="Claude Fable 5",
        context_window=1_000_000,
        model_type="max",
        chars_per_token=3.0,
        supports_thinking=True,
        supports_vision=True,
    ),
    # https://platform.claude.com/docs/en/models/opus-5-6/overview (2026-12-24)
    ModelInfo(
        provider=PROVIDER_ANTHROPIC,
        model="claude-opus-5-6",
        vertex_model="claude-opus-5-6",
        display_name="Claude Opus 5.6",
        context_window=1_000_000,
        model_type="powerful",
        chars_per_token=3.0,
        supports_thinking=True,
        supports_vision=True,
        default_settings={"anthropic_thinking": {"type": "adaptive", "display": "summarized"}},
    ),
    # https://platform.claude.com/docs/en/models/opus-5-5/overview
    ModelInfo(
        provider=PROVIDER_ANTHROPIC,
        model="claude-opus-5-5",
        vertex_model="claude-opus-5-5",
        display_name="Claude Opus 5.5",
        context_window=1_000_000,
        model_type="powerful",
        chars_per_token=3.0,
        supports_thinking=True,
        supports_vision=True,
        default_settings={"anthropic_thinking": {"type": "adaptive", "display": "summarized"}},
    ),
    # https://platform.claude.com/docs/en/models/sonnet-5-6/overview (2026-12-24)
    ModelInfo(
        provider=PROVIDER_ANTHROPIC,
        model="claude-sonnet-5-6",
        vertex_model="claude-sonnet-5-6",
        display_name="Claude Sonnet 5.6",
        context_window=1_000_000,
        model_type="standard",
        chars_per_token=3.0,
        supports_thinking=True,
        supports_vision=True,
        default_settings={"anthropic_thinking": {"type": "adaptive", "display": "summarized"}},
    ),
    # https://platform.claude.com/docs/en/models/sonnet-5-5/overview
    ModelInfo(
        provider=PROVIDER_ANTHROPIC,
        model="claude-sonnet-5-5",
        vertex_model="claude-sonnet-5-5",
        display_name="Claude Sonnet 5.5",
        context_window=1_000_000,
        model_type="standard",
        chars_per_token=3.0,
        supports_thinking=True,
        supports_vision=True,
        default_settings={"anthropic_thinking": {"type": "adaptive", "display": "summarized"}},
    ),
    # Model Garden: Claude Sonnet 5 on Google Cloud.
    ModelInfo(
        provider=PROVIDER_ANTHROPIC,
        model="claude-sonnet-5",
        vertex_model="claude-sonnet-5",
        display_name="Claude Sonnet 5",
        context_window=1_000_000,
        model_type="standard",
        chars_per_token=3.0,
        supports_thinking=True,
        supports_vision=True,
    ),
    # https://platform.claude.com/docs/en/models/haiku-5-5/overview
    ModelInfo(
        provider=PROVIDER_ANTHROPIC,
        model="claude-haiku-5-5",
        vertex_model="claude-haiku-5-5",
        display_name="Claude Haiku 5.5",
        context_window=1_000_000,
        model_type="light",
        chars_per_token=3.0,
        supports_thinking=True,
        supports_vision=True,
        default_settings={"anthropic_thinking": {"type": "adaptive", "display": "summarized"}},
    ),
    # Model Garden: Claude Haiku 4.5 on Google Cloud.
    ModelInfo(
        provider=PROVIDER_ANTHROPIC,
        model="claude-haiku-4-5",
        vertex_model="claude-haiku-4-5",
        display_name="Claude Haiku 4.5",
        context_window=200_000,
        model_type="light",
        chars_per_token=4.0,
        supports_vision=True,
    ),
    # https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/4-carbon
    ModelInfo(
        provider=PROVIDER_GOOGLE,
        model="gemini-4-carbon",
        display_name="Gemini 4 Carbon",
        context_window=1_048_576,
        model_type="max",
        supports_thinking=True,
        supports_vision=True,
        vertex_model="gemini-4-carbon",
        vertex_default_location="eu",
        vertex_supported_locations=("global", "us", "eu"),
    ),
    # https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/4-neon
    ModelInfo(
        provider=PROVIDER_GOOGLE,
        model="gemini-4-neon",
        display_name="Gemini 4 Neon",
        context_window=1_048_576,
        model_type="powerful",
        supports_thinking=True,
        supports_vision=True,
        vertex_model="gemini-4-neon",
        vertex_default_location="eu",
        vertex_supported_locations=("global", "us", "eu"),
    ),
    # The first Standard model a deployment can default to runs Google's helpers too.
    # https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/helium (2026-12-18).
    ModelInfo(
        provider=PROVIDER_GOOGLE,
        model="gemini-helium",
        display_name="Gemini Helium",
        context_window=1_048_576,
        model_type="standard",
        supports_thinking=True,
        supports_vision=True,
        vertex_model="gemini-helium",
        # Vertex doesn't serve Helium from `eu`.
        vertex_default_location="global",
        vertex_supported_locations=("global", "us"),
    ),
    # https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/4-hydrogen
    ModelInfo(
        provider=PROVIDER_GOOGLE,
        model="gemini-4-hydrogen",
        display_name="Gemini 4 Hydrogen",
        context_window=1_048_576,
        model_type="standard",
        supports_thinking=True,
        supports_vision=True,
        vertex_model="gemini-4-hydrogen",
        vertex_default_location="eu",
        vertex_supported_locations=("global", "us", "eu"),
    ),
    # Google: Vertex regions checked against model cards on 2026-09-07.
    # https://docs.cloud.google.com/gemini-enterprise-agent-platform/resources/locations
    ModelInfo(
        provider=PROVIDER_GOOGLE,
        model="gemini-3.8-flash",
        display_name="Gemini 3.8 Flash",
        context_window=1_048_576,
        model_type="standard",
        chars_per_token=4.0,
        supports_thinking=True,
        supports_vision=True,
        vertex_model="gemini-3.8-flash",
        vertex_default_location="eu",
        vertex_supported_locations=("global", "us", "eu"),
    ),
    ModelInfo(
        provider=PROVIDER_GOOGLE,
        model="gemini-3.5-flash-lite",
        display_name="Gemini 3.5 Flash-Lite",
        context_window=1_048_576,
        model_type="light",
        chars_per_token=4.0,
        supports_thinking=True,
        supports_vision=True,
        vertex_model="gemini-3.5-flash-lite",
        vertex_default_location="eu",
        vertex_supported_locations=("global", "us", "eu"),
    ),
    ModelInfo(
        provider=PROVIDER_GOOGLE,
        model="gemini-3.1-flash-lite",
        display_name="Gemini 3.1 Flash Lite",
        context_window=1_048_576,
        model_type="light",
        chars_per_token=4.0,
        supports_vision=True,
        vertex_model="gemini-3.1-flash-lite",
        vertex_default_location="eu",
        vertex_supported_locations=("global", "us", "eu"),
    ),
    # Meta Muse (direct Meta Model API and Vertex publisher Responses API), checked 2026-12-16.
    # https://dev.meta.ai/docs/models
    ModelInfo(
        provider=PROVIDER_META,
        model="muse-wonder-1.0",
        display_name="Muse Wonder",
        context_window=1_048_576,
        model_type="powerful",
        supports_thinking=True,
        supports_vision=True,
        vertex_model="muse-wonder-1.0",
        partner_transport="responses",
        vertex_default_location="global",
        vertex_supported_locations=("global",),
    ),
    ModelInfo(
        provider=PROVIDER_META,
        model="muse-spark-1.3",
        display_name="Muse Spark 1.3",
        context_window=1_048_576,
        model_type="standard",
        supports_thinking=True,
        supports_vision=True,
        vertex_model="muse-spark-1.3",
        partner_transport="responses",
        vertex_default_location="global",
        vertex_supported_locations=("global",),
    ),
    # Model Garden Llama 4 cards; streaming, tools, JSON, and vision probed 2026-09-07.
    # https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/partner-models/llama/llama4-maverick
    ModelInfo(
        provider=PROVIDER_META,
        model="llama-4-maverick",
        display_name="Llama 4 Maverick",
        default_settings={"max_tokens": 8192},
        context_window=524_288,
        model_type="standard",
        supports_vision=True,
        supports_direct=False,
        vertex_model="meta/llama-4-maverick-17b-128e-instruct-maas",
        partner_transport="chat-completions",
        vertex_default_location="us-east5",
        vertex_supported_locations=("us-east5",),
    ),
    # https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/partner-models/llama/llama4-scout
    ModelInfo(
        provider=PROVIDER_META,
        model="llama-4-scout",
        display_name="Llama 4 Scout",
        default_settings={"max_tokens": 8192},
        context_window=1_310_720,
        model_type="light",
        supports_vision=True,
        supports_direct=False,
        vertex_model="meta/llama-4-scout-17b-16e-instruct-maas",
        partner_transport="chat-completions",
        vertex_default_location="us-east5",
        vertex_supported_locations=("us-east5",),
    ),
    # Model Garden Muse Ember 1.1 card (Preview), checked 2026-12-08. Proprietary, Responses only.
    # https://docs.cloud.google.com/gemini/platform/models/partner-models/meta/muse-ember-1-1
    ModelInfo(
        provider=PROVIDER_META,
        model="muse-ember-1.1",
        display_name="Muse Ember 1.1",
        context_window=1_048_576,
        model_type="light",
        supports_thinking=True,
        supports_vision=True,
        vertex_model="muse-ember-1.1",
        partner_transport="responses",
        vertex_default_location="global",
        vertex_supported_locations=("global",),
    ),
    # Publisher API, regions, and context: Google's Mistral model guide.
    # https://docs.cloud.google.com/vertex-ai/generative-ai/docs/partner-models/mistral
    ModelInfo(
        provider=PROVIDER_MISTRAL,
        model="mistral-small-2503",
        display_name="Mistral Small 3.1",
        context_window=128_000,
        model_type="light",
        supports_vision=True,
        vertex_model="mistralai/mistral-small-2503@001",
        partner_transport="mistral-publisher",
        vertex_default_location="europe-west4",
        vertex_supported_locations=("us-central1", "europe-west4"),
    ),
    # https://docs.cloud.google.com/gemini/platform/models/partner-models/grok/grok-4-7
    # Context from https://docs.grok.com/docs/models. Checked 2026-12-24.
    ModelInfo(
        provider=PROVIDER_XAI,
        model="grok-4-7",
        display_name="Grok 4.7",
        context_window=500_000,
        model_type="powerful",
        supports_thinking=True,
        supports_vision=True,
        vertex_model="xai/grok-4.7",
        partner_transport="chat-completions",
        vertex_default_location="global",
        # Vertex also lists the `us` multi-region, which partner_base_url doesn't build.
        vertex_supported_locations=("global",),
    ),
    # Model Garden Grok 4.20 cards; streaming, tools, JSON, and vision probed 2026-09-05.
    # https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/partner-models/grok/grok-4-20
    ModelInfo(
        provider=PROVIDER_XAI,
        model="grok-4-20-reasoning",
        display_name="Grok 4.20 (Reasoning)",
        context_window=2_000_000,
        model_type="powerful",
        supports_tools=True,
        supports_thinking=True,
        supports_vision=True,
        supports_structured_output=True,
        vertex_model="xai/grok-4.20-reasoning",
        partner_transport="chat-completions",
        vertex_default_location="global",
        vertex_supported_locations=("global",),
    ),
    ModelInfo(
        provider=PROVIDER_XAI,
        model="grok-4-20-non-reasoning",
        display_name="Grok 4.20 (Non-reasoning)",
        context_window=2_000_000,
        model_type="standard",
        supports_tools=True,
        supports_thinking=False,
        supports_vision=True,
        supports_structured_output=True,
        vertex_model="xai/grok-4.20-non-reasoning",
        partner_transport="chat-completions",
        vertex_default_location="global",
        vertex_supported_locations=("global",),
    ),
)

_INDEX: dict[tuple[str, str], ModelInfo] = {(info.provider, info.model): info for info in _CATALOG}


# Decisions-only models answer typed questions and write no text, so agents can't select them.
_DECISION_MODELS: tuple[ModelInfo, ...] = (
    # https://ai.google.dev/gemini-api/docs/models/gemini-decision-2
    ModelInfo(
        provider=PROVIDER_GOOGLE,
        model=GEMINI_DECISION_MODEL,
        display_name="Gemini Decision 2",
        context_window=262_144,
        model_type="light",
        supports_tools=False,
        supports_vision=True,
        supports_structured_output=False,
        # Preview: https://docs.cloud.google.com/gemini/platform/models/gemini/decision (2026-12-18).
        vertex_model="gemini-decision-2",
        vertex_default_location="eu",
        vertex_supported_locations=("global", "us", "eu"),
    ),
)


def find_decision_model(provider: str, model: str) -> ModelInfo | None:
    """Return the Decisions-only model entry, or None if not known."""
    return next(
        (info for info in _DECISION_MODELS if (info.provider, info.model) == (provider, model)),
        None,
    )


def list_decision_models() -> list[ModelInfo]:
    """Return Decisions-only models, which only helper tools can select."""
    return list(_DECISION_MODELS)


def find_model(provider: str, model: str) -> ModelInfo | None:
    """Return the catalog entry, or None if not known."""
    return _INDEX.get((provider, model))


def get_model(provider: str, model: str) -> ModelInfo:
    """Return the catalog entry or raise if the model is not known."""
    info = _INDEX.get((provider, model))
    if info is None:
        raise ModelConfigurationError(
            f"Unknown model '{provider}:{model}'. Not present in the model catalog.",
            details={"provider": provider, "model": model},
        )
    return info


def qualified_id(provider: str, model: str) -> str:
    """Provider-qualified id for a known model, validating membership first."""
    return get_model(provider, model).qualified_id


def list_models(*, include_deprecated: bool = False) -> list[ModelInfo]:
    """All catalog entries, deprecated ones excluded unless requested."""
    return [m for m in _CATALOG if include_deprecated or not m.deprecated]
