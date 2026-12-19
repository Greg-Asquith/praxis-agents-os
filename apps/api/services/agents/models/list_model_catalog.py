# apps/api/services/agents/models/list_model_catalog.py

"""List the model catalog entries usable with the current runtime settings."""

from models.workspace import Workspace
from services.agents.models.domain import (
    PROVIDER_ANTHROPIC,
    PROVIDER_AZURE,
    PROVIDER_GOOGLE,
    PROVIDER_META,
    PROVIDER_MISTRAL,
    PROVIDER_OPENAI,
    PROVIDER_XAI,
    ModelInfo,
)
from services.agents.models.registry import list_decision_models, list_models
from services.agents.models.resolution import workspace_default_model
from services.agents.models.schemas import (
    ModelCatalogDefaults,
    ModelCatalogEntry,
    ModelCatalogProvider,
    ModelCatalogResponse,
)
from services.agents.models.utils import (
    is_default_candidate,
    is_model_available,
    is_provider_configured,
    provider_transport,
)
from services.agents.models.validate_vertex_configuration import validate_vertex_configuration
from services.media.video_tools_available import video_tools_available

_PROVIDER_DISPLAY_NAMES = {
    PROVIDER_OPENAI: "OpenAI",
    PROVIDER_ANTHROPIC: "Anthropic",
    PROVIDER_GOOGLE: "Google",
    PROVIDER_AZURE: "Azure OpenAI",
    PROVIDER_META: "Meta",
    PROVIDER_MISTRAL: "Mistral AI",
    PROVIDER_XAI: "xAI",
}

_PROVIDER_ORDER = (
    PROVIDER_OPENAI,
    PROVIDER_ANTHROPIC,
    PROVIDER_GOOGLE,
    PROVIDER_AZURE,
    PROVIDER_META,
    PROVIDER_MISTRAL,
    PROVIDER_XAI,
)


def list_model_catalog(workspace: Workspace | None = None) -> ModelCatalogResponse:
    """Return configured non-deprecated models, the workspace default, and video availability."""
    validate_vertex_configuration()
    configured_providers = {
        provider for provider in _PROVIDER_ORDER if is_provider_configured(provider)
    }
    available_models = [model for model in list_models() if is_model_available(model)]
    available_ids = {model.qualified_id for model in available_models}

    return ModelCatalogResponse(
        providers=[
            ModelCatalogProvider(
                provider=provider,
                display_name=_PROVIDER_DISPLAY_NAMES[provider],
                transport=provider_transport(provider),
                configured=provider in configured_providers,
                model_count=sum(1 for model in available_models if model.provider == provider),
                model_type_defaults=_model_type_defaults(provider, available_models),
            )
            for provider in _PROVIDER_ORDER
        ],
        models=[_catalog_entry(model) for model in available_models],
        decision_models=[
            _catalog_entry(model) for model in list_decision_models() if is_model_available(model)
        ],
        defaults=ModelCatalogDefaults(
            agent_model=_default_if_available(
                *workspace_default_model(workspace),
                available_ids,
            ),
        ),
        video_tools_available=video_tools_available(),
    )


def _catalog_entry(model: ModelInfo) -> ModelCatalogEntry:
    return ModelCatalogEntry(
        id=model.qualified_id,
        provider=model.provider,
        model=model.model,
        display_name=model.display_name,
        context_window=model.context_window,
        model_type=model.model_type,
        supports_tools=model.supports_tools,
        supports_thinking=model.supports_thinking,
        supports_vision=model.supports_vision,
        supports_structured_output=model.supports_structured_output,
        default_settings=dict(model.default_settings),
    )


def _model_type_defaults(provider: str, models: list[ModelInfo]) -> dict[str, str]:
    defaults: dict[str, str] = {}
    for model in models:
        if (
            model.provider == provider
            and model.model_type not in defaults
            and is_default_candidate(model)
        ):
            defaults[model.model_type] = model.qualified_id
    return defaults


def _default_if_available(provider: str, model: str, available_ids: set[str]) -> str | None:
    qualified_id = f"{provider}:{model}"
    return qualified_id if qualified_id in available_ids else None
