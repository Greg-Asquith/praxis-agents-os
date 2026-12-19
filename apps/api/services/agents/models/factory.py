# apps/api/services/agents/models/factory.py

"""Construct a Pydantic AI model instance from a resolved spec.

Credentials are injected explicitly (never relying on Pydantic AI's implicit
env-var pickup) via the ``provider_api_key`` seam. Google and Anthropic can route
through their direct APIs or Vertex AI depending on settings. Keeping construction
here means the runtime loop stays library-agnostic.

Each provider's SDK is imported inside the builder that uses it, so a cold
start loads none of them and a deployment only ever loads the providers it calls.
"""

from typing import TYPE_CHECKING

from pydantic_ai.models import Model

from core.settings import settings
from services.agents.models.domain import (
    PROVIDER_ANTHROPIC,
    PROVIDER_AZURE,
    PROVIDER_GOOGLE,
    PROVIDER_META,
    PROVIDER_OPENAI,
    VERTEX_PARTNER_PROVIDERS,
    ModelConfigurationError,
    ResolvedModel,
)
from services.agents.models.utils import (
    provider_api_key,
    provider_model_profile,
    provider_transport,
    retrying_http_client,
)
from services.agents.models.vertex_clients import (
    get_anthropic_vertex_client,
    get_google_vertex_client,
)
from services.agents.models.vertex_meta_profile import VertexMetaJsonSchemaTransformer
from services.agents.models.vertex_mistral_client import get_vertex_mistral_client
from services.agents.models.vertex_openai_client import get_vertex_openai_client, partner_base_url

if TYPE_CHECKING:
    from pydantic_ai.models.decision import DecisionModel, DecisionModelSettings
    from pydantic_ai.providers.google import GoogleProvider
    from pydantic_ai.providers.openai import OpenAIProvider


def build_model(spec: ResolvedModel) -> Model:
    """Build a ready-to-run Pydantic AI model for the resolved spec."""
    model_settings = _model_settings_for(spec)

    if spec.provider == PROVIDER_ANTHROPIC:
        return _build_anthropic_model(spec, model_settings)

    if spec.provider == PROVIDER_OPENAI:
        return _build_openai_model(spec, model_settings)

    if spec.provider == PROVIDER_GOOGLE:
        return _build_google_model(spec, model_settings)

    if spec.provider == PROVIDER_AZURE:
        return _build_azure_model(spec, model_settings)

    if spec.provider == PROVIDER_META and spec.partner_transport is None:
        return _build_meta_model(spec, model_settings)

    if spec.provider in VERTEX_PARTNER_PROVIDERS:
        return _build_partner_model(spec, model_settings)

    raise ModelConfigurationError(
        f"Unsupported model provider '{spec.provider}'.",
        details={"provider": spec.provider},
    )


def _build_anthropic_model(spec: ResolvedModel, model_settings) -> Model:
    from pydantic_ai.models.anthropic import AnthropicModel
    from pydantic_ai.providers.anthropic import AnthropicProvider

    if provider_transport(PROVIDER_ANTHROPIC) == "google-cloud":
        provider = AnthropicProvider(anthropic_client=get_anthropic_vertex_client())
    else:
        provider = AnthropicProvider(
            api_key=provider_api_key(PROVIDER_ANTHROPIC),
            http_client=retrying_http_client(),
        )
    provider.client.max_retries = 0
    model = AnthropicModel(
        spec.transport_model,
        provider=provider,
        profile=provider_model_profile(spec.provider, spec.transport_model),
        settings=model_settings,
    )
    thinking = (model_settings or {}).get("anthropic_thinking")
    thinking_type = thinking.get("type") if isinstance(thinking, dict) else None
    if (thinking_type == "disabled" and model.profile.get("thinking_always_enabled")) or (
        thinking_type == "enabled" and model.profile.get("anthropic_disallows_budget_thinking")
    ):
        raise ModelConfigurationError(
            "This Claude model requires adaptive thinking. Choose a thinking effort instead.",
            details={"provider": spec.provider, "model": spec.model},
        )
    return model


def openai_provider() -> "OpenAIProvider":
    """Direct OpenAI provider whose retries belong to the shared HTTP client."""
    from pydantic_ai.providers.openai import OpenAIProvider

    provider = OpenAIProvider(
        base_url=settings.OPENAI_BASE_URL,
        api_key=provider_api_key(PROVIDER_OPENAI),
        http_client=retrying_http_client(),
    )
    provider.client.max_retries = 0
    return provider


def google_api_provider() -> "GoogleProvider":
    """Gemini Developer API provider whose retries belong to the shared HTTP client."""
    from google.genai.types import HttpRetryOptions
    from pydantic_ai.providers.google import GoogleProvider

    return GoogleProvider(
        api_key=provider_api_key(PROVIDER_GOOGLE),
        retry_options=HttpRetryOptions(attempts=1),
        http_client=retrying_http_client(),
    )


def _google_provider(model: str) -> "GoogleProvider":
    """Gemini Developer API by default; Vertex AI (ADC) when configured."""
    from pydantic_ai.providers.google import GoogleProvider

    if settings.GOOGLE_VERTEX_AI:
        return GoogleProvider(client=get_google_vertex_client(model))
    return google_api_provider()


def build_decision_model(spec: ResolvedModel) -> "tuple[DecisionModel, DecisionModelSettings]":
    """Build a Decisions API model and the request settings its callers send."""
    if spec.provider == PROVIDER_OPENAI:
        from pydantic_ai.models.openai_decisions import OpenAIDecisionsModel

        # Each request is unique, so OpenAI's implicit cache write would never be read back.
        no_cache: DecisionModelSettings = {
            "extra_body": {"prompt_cache_options": {"mode": "explicit"}}
        }
        return OpenAIDecisionsModel(spec.transport_model, provider=openai_provider()), no_cache
    if spec.provider == PROVIDER_GOOGLE:
        from pydantic_ai.models.google_decisions import GoogleDecisionsModel

        # Gemini Decisions has no context caching.
        return GoogleDecisionsModel(spec.transport_model, provider=_google_provider(spec.model)), {}
    raise ModelConfigurationError(
        f"No Decisions API serves '{spec.qualified_id}' on this deployment.",
        details={"provider": spec.provider, "model": spec.model},
    )


def _build_openai_model(spec: ResolvedModel, model_settings) -> Model:
    from pydantic_ai.models.openai import OpenAIResponsesModel

    return OpenAIResponsesModel(
        spec.transport_model,
        provider=openai_provider(),
        profile=provider_model_profile(spec.provider, spec.transport_model),
        settings=model_settings,
    )


def _build_google_model(spec: ResolvedModel, model_settings) -> Model:
    from pydantic_ai.models.google import GoogleModel

    return GoogleModel(
        spec.transport_model,
        provider=_google_provider(spec.model),
        profile=provider_model_profile(spec.provider, spec.transport_model),
        settings=model_settings,
    )


def _model_settings_for(spec: ResolvedModel):
    # Announcing the <system> tag from the first request keeps the cached prompt start fixed.
    model_settings = {"framing_announcement": "always", **spec.settings}
    if settings.AGENT_PROMPT_CACHE_ENABLED:
        # Pydantic AI places breakpoints where the provider needs them and ignores the rest.
        model_settings = {"cache": True, **model_settings}
    return model_settings


def _build_partner_model(spec: ResolvedModel, model_settings) -> Model:
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.profiles.openai import OpenAIModelProfile
    from pydantic_ai.providers.openai import OpenAIProvider

    if not settings.VERTEX_PARTNER_MODELS_ENABLED:
        raise ModelConfigurationError(
            "Vertex partner models require VERTEX_PARTNER_MODELS_ENABLED=true.",
            details={"provider": spec.provider},
        )
    project = spec.vertex_project
    if not project:
        raise ModelConfigurationError(
            "Vertex AI requires a project (GOOGLE_VERTEX_PROJECT or GCP_PROJECT_ID).",
            details={"provider": spec.provider},
        )
    if not spec.vertex_location or spec.partner_transport not in (
        "chat-completions",
        "mistral-publisher",
        "responses",
    ):
        raise ModelConfigurationError(
            "Vertex partner models require resolved transport and location metadata.",
            details={"provider": spec.provider, "model": spec.model},
        )
    if spec.partner_transport == "responses":
        return _build_partner_responses_model(spec, project, model_settings)
    model_id = spec.transport_model
    profile = None
    if spec.partner_transport == "mistral-publisher":
        client = get_vertex_mistral_client(project, spec.vertex_location, model_id)
        model_id = model_id.split("/", 1)[1].split("@", 1)[0]
        profile = OpenAIModelProfile(
            supports_json_schema_output=True,
            openai_chat_supports_max_completion_tokens=False,
        )
    else:
        client = get_vertex_openai_client()
    if spec.provider == PROVIDER_META:
        profile = OpenAIModelProfile(
            json_schema_transformer=VertexMetaJsonSchemaTransformer,
            supports_json_schema_output=True,
            supports_json_object_output=True,
            openai_supports_strict_tool_definition=False,
        )
    provider = OpenAIProvider(
        base_url=partner_base_url(project, spec.vertex_location),
        api_key="unused",
        http_client=client,
    )
    provider.client.max_retries = 0
    return OpenAIChatModel(model_id, provider=provider, profile=profile, settings=model_settings)


def _build_meta_model(spec: ResolvedModel, model_settings) -> Model:
    """Direct Meta Model API (`api.meta.ai`), using the shared retrying transport."""
    from pydantic_ai.models.openai import OpenAIResponsesModel
    from pydantic_ai.providers.meta import MetaProvider

    provider = MetaProvider(
        api_key=provider_api_key(PROVIDER_META),
        http_client=retrying_http_client(),
    )
    provider.client.max_retries = 0
    return OpenAIResponsesModel(
        spec.transport_model,
        provider=provider,
        profile=provider_model_profile(spec.provider, spec.transport_model),
        settings=model_settings,
    )


def _build_partner_responses_model(spec: ResolvedModel, project: str, model_settings) -> Model:
    """Meta Muse on Vertex: the publisher's stateless Responses API, with ADC."""
    from pydantic_ai.models.openai import OpenAIResponsesModel
    from pydantic_ai.providers.meta import MetaProvider

    provider = MetaProvider(
        base_url=partner_base_url(project, spec.vertex_location, publisher=spec.provider),
        api_key="unused",
        http_client=get_vertex_openai_client(),
    )
    provider.client.max_retries = 0
    return OpenAIResponsesModel(
        spec.transport_model,
        provider=provider,
        profile=provider_model_profile(spec.provider, spec.transport_model),
        settings=model_settings,
    )


def _build_azure_model(spec: ResolvedModel, model_settings) -> Model:
    """Azure OpenAI is deployment-based: prefer the agent's azure_deployment."""
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.azure import AzureProvider

    endpoint = (settings.AZURE_OPENAI_ENDPOINT or "").strip()
    if not endpoint:
        raise ModelConfigurationError(
            "Azure OpenAI requires AZURE_OPENAI_ENDPOINT.",
            details={"provider": PROVIDER_AZURE},
        )

    provider = AzureProvider(
        azure_endpoint=endpoint,
        api_version=settings.AZURE_OPENAI_API_VERSION,
        api_key=provider_api_key(PROVIDER_AZURE),
        http_client=retrying_http_client(),
    )
    provider.client.max_retries = 0
    deployment = spec.azure_deployment or spec.transport_model
    return OpenAIChatModel(deployment, provider=provider, settings=model_settings)
