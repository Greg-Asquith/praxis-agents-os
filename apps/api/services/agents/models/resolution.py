# apps/api/services/agents/models/resolution.py

"""Resolve which model to run for an agent or a fixed utility use case.

Resolution is agent-driven: every agent carries its own provider/model/settings,
so delegation to a specialist agent automatically inherits that agent's model.
Non-agent utility models, such as conversation naming and native helper tools,
resolve from settings-owned constants.
"""

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from pydantic_ai import ModelRetry

from core.settings import settings
from services.agents.models.domain import (
    DECISIONS_MODELS,
    DEFAULT_MAX_STEPS,
    PROVIDER_ANTHROPIC,
    PROVIDER_AZURE,
    PROVIDER_GOOGLE,
    PROVIDER_OPENAI,
    VERTEX_PARTNER_PROVIDERS,
    ModelConfigurationError,
    ModelContextBudget,
    ModelInfo,
    ResolvedModel,
    has_vertex_model_id,
)
from services.agents.models.registry import (
    find_decision_model,
    find_model,
    get_model,
    list_models,
)
from services.agents.models.utils import (
    has_provider_api_key,
    is_default_candidate,
    is_model_available,
    is_vertex_model_enabled,
    openai_data_residency_region,
    partner_location,
    provider_transport,
    vertex_project,
)
from services.agents.models.validate_vertex_configuration import (
    validate_vertex_configuration,
)
from services.agents.models.vertex_clients import google_vertex_location


def _require_active(provider: str, model: str) -> ModelInfo:
    """Return the catalog entry, rejecting unknown and deprecated models."""
    info = get_model(provider, model)
    if info.deprecated:
        raise ModelConfigurationError(
            f"Model '{provider}:{model}' is deprecated and cannot be used for new runs.",
            details={"provider": provider, "model": model},
        )
    if not is_vertex_model_enabled(info):
        raise ModelConfigurationError(
            f"Model '{provider}:{model}' is not enabled for this deployment's Vertex AI project.",
            details={"provider": provider, "model": model},
        )
    return info


def _transport_model(info: ModelInfo) -> str:
    """Returns the provider-facing model ID for the active transport."""
    if provider_transport(info.provider) == "direct":
        if not info.supports_direct:
            raise ModelConfigurationError(
                f"Model '{info.provider}:{info.model}' is only available through Google Cloud.",
                details={"provider": info.provider, "model": info.model},
            )
        return info.model
    if has_vertex_model_id(info.vertex_model):
        return info.vertex_model
    raise ModelConfigurationError(
        f"Model '{info.provider}:{info.model}' has no Vertex AI model ID.",
        details={"provider": info.provider, "model": info.model, "setting": "vertex_model"},
    )


def resolve_catalog_model(
    provider: str,
    model: str,
    *,
    settings_overrides: Mapping[str, Any] | None = None,
    max_steps: int = DEFAULT_MAX_STEPS,
) -> ResolvedModel:
    """Resolves an active catalog entry to its provider-facing model ID."""
    validate_vertex_configuration()
    info = _require_active(provider, model)
    partner = (
        provider in VERTEX_PARTNER_PROVIDERS and provider_transport(provider) == "google-cloud"
    )
    merged: dict[str, Any] = {
        **info.default_settings,
        **(settings_overrides or {}),
    }
    _apply_openai_reasoning_summary(provider, merged)
    location = partner_location(info) if partner else None
    return ResolvedModel(
        provider=provider,
        model=model,
        transport_model=_transport_model(info),
        settings=merged,
        max_steps=max_steps,
        partner_transport=info.partner_transport if partner else None,
        vertex_project=vertex_project() if partner else None,
        vertex_location=location,
        pricing_region=location or _pricing_region(provider, model),
    )


def _pricing_region(provider: str, model: str) -> str | None:
    """Returns the serving region for Vertex transports and OpenAI data residency hosts."""
    if provider == PROVIDER_OPENAI:
        return openai_data_residency_region()
    if provider_transport(provider) == "direct":
        return None
    if provider == PROVIDER_GOOGLE:
        return google_vertex_location(model)
    if provider == PROVIDER_ANTHROPIC:
        return settings.ANTHROPIC_VERTEX_LOCATION
    return None


def google_standard_model() -> str:
    """Return Google's first Standard model this deployment can default to, for its helpers."""
    return next(
        (
            info.model
            for info in list_models()
            if info.provider == PROVIDER_GOOGLE
            and info.model_type == "standard"
            and is_default_candidate(info)
        ),
        # Without Google configured, callers find this one unavailable.
        "gemini-helium",
    )


def video_understanding_model() -> str:
    """Return the Google model that watches video: the setting, else the Standard default."""
    return settings.VIDEO_UNDERSTANDING_MODEL or google_standard_model()


def configured_helper_providers(
    supported: Sequence[str],
    *,
    is_configured: Callable[[str], bool] = has_provider_api_key,
) -> tuple[str, ...]:
    """Returns configured helper providers from a caller-owned ordered allowlist.

    The caller keeps provider-specific eligibility policy by supplying the
    allowlist and, when needed, its credential predicate.
    """
    return tuple(provider for provider in supported if is_configured(provider))


def has_available_helper_model(provider: str, defaults: Mapping[str, str]) -> bool:
    """Returns whether a provider's default helper model can run on this deployment."""
    model = defaults.get(provider)
    info = (find_model(provider, model) or find_decision_model(provider, model)) if model else None
    return info is not None and not info.deprecated and is_model_available(info)


def format_provider_list(providers: Sequence[str]) -> str:
    """Formats provider names for registered tool descriptions and errors."""
    if not providers:
        return "none"
    if len(providers) == 1:
        return providers[0]
    if len(providers) == 2:
        return " and ".join(providers)
    return f"{', '.join(providers[:-1])}, and {providers[-1]}"


def require_configured_provider(
    provider: str,
    *,
    configured: Sequence[str],
    supported: Sequence[str],
    tool_name: str,
) -> None:
    """Requires a provider configured for one caller-owned helper policy."""
    if provider in supported and provider in configured:
        return
    if not configured:
        raise ModelRetry(f"No native {tool_name} providers are configured.")
    raise ModelRetry(
        f"Provider '{provider}' is not configured for native {tool_name}. "
        f"Available configured providers: {', '.join(configured)}."
    )


def require_helper_model(
    *,
    provider: str,
    model: str | None,
    supported: Sequence[str],
    defaults: Mapping[str, str],
    tool_name: str,
    require_structured_output: bool = False,
) -> ResolvedModel:
    """Resolves an active catalog model without encoding helper selection policy.

    Callers retain configured-provider checks, agent-model inheritance, fixed
    provider pins, and settings-owned request limits.
    """
    normalized_provider = provider.strip().lower()
    normalized_model = model.strip() if model is not None else None
    if normalized_provider not in supported:
        raise ModelRetry(f"Provider '{normalized_provider}' does not support native {tool_name}.")
    resolved_model = normalized_model or defaults.get(normalized_provider)
    if resolved_model is None:
        raise ModelRetry(f"Provider '{normalized_provider}' does not support native {tool_name}.")

    try:
        info = _require_active(normalized_provider, resolved_model)
    except ModelConfigurationError as exc:
        if find_model(normalized_provider, resolved_model) is not None:
            raise ModelRetry(exc.message) from exc
        raise ModelRetry(
            f"Unknown native {tool_name} helper model. Choose a model from the "
            f"{normalized_provider} model catalog or omit model."
        ) from exc
    if require_structured_output and not info.supports_structured_output:
        raise ModelRetry(
            f"Model '{normalized_provider}:{resolved_model}' does not support structured output."
        )
    return resolve_catalog_model(
        normalized_provider,
        resolved_model,
    )


def resolve_agent_model(agent, *, workspace) -> ResolvedModel:
    """Resolve the model for an agent, falling back to workspace then settings defaults.

    Precedence per field: the agent's own column, else the workspace default
    pair when set, else the settings default pair. The agent's
    ``model_settings`` override the catalog defaults shallowly.
    """
    provider, model = effective_model_pair(agent, workspace=workspace)

    # Azure is deployment-based: the deployment name is customer-defined and not
    # part of the Python catalog, so membership is not validated for it.
    max_steps = agent.max_steps or DEFAULT_MAX_STEPS
    if provider != PROVIDER_AZURE:
        return resolve_catalog_model(
            provider,
            model,
            settings_overrides=agent.model_settings,
            max_steps=max_steps,
        )

    merged = dict(agent.model_settings or {})
    _apply_openai_reasoning_summary(provider, merged)
    return ResolvedModel(
        provider=provider,
        model=model,
        transport_model=model,
        settings=merged,
        max_steps=max_steps,
        azure_deployment=agent.azure_deployment,
    )


def effective_model_pair(agent, *, workspace) -> tuple[str, str]:
    """Return the agent's provider and model with each unset column taken from the default."""
    default_provider, default_model = workspace_default_model(workspace)
    return agent.model_provider or default_provider, agent.model or default_model


def workspace_default_model(workspace) -> tuple[str, str]:
    """Return the workspace default provider and model, else the settings default."""
    if workspace is not None and workspace.default_model_provider and workspace.default_model:
        return workspace.default_model_provider, workspace.default_model
    return settings.DEFAULT_MODEL_PROVIDER, settings.DEFAULT_MODEL


def _apply_openai_reasoning_summary(provider: str, merged: dict[str, Any]) -> None:
    """Ask OpenAI's Responses API for a readable reasoning summary when thinking is on.

    Without this the Responses API returns only encrypted reasoning (a signature with
    empty content), so the transcript can never show real thinking. The unified
    ``thinking`` setting only controls reasoning effort, so request the summary here.
    """
    if provider != PROVIDER_OPENAI or not merged.get("thinking"):
        return
    merged.setdefault("openai_reasoning_summary", "auto")


def resolve_naming_model() -> ResolvedModel:
    """Resolve the fixed model used to generate conversation titles."""
    provider = settings.CONVERSATION_NAMING_PROVIDER
    model = settings.CONVERSATION_NAMING_MODEL
    return resolve_catalog_model(provider, model)


def resolve_history_summary_model() -> ResolvedModel:
    """Resolve the fixed model used by out-of-band history compaction."""
    provider = settings.AGENT_HISTORY_SUMMARY_MODEL_PROVIDER
    model = settings.AGENT_HISTORY_SUMMARY_MODEL
    return resolve_catalog_model(provider, model)


def resolve_dream_model() -> ResolvedModel:
    """Resolve the fixed model that learns from finished conversations."""
    return resolve_catalog_model(settings.MEMORY_DREAM_MODEL_PROVIDER, settings.MEMORY_DREAM_MODEL)


def resolve_decision_model(provider: str, model: str) -> ResolvedModel:
    """Resolve a model that answers through its provider's Decisions API."""
    return ResolvedModel(
        provider=provider,
        model=model,
        transport_model=model,
        settings={},
        max_steps=1,
        pricing_region=_pricing_region(provider, model),
    )


def resolve_progress_review_model() -> ResolvedModel:
    """Resolve the fixed model that reviews a run's progress at its step limit."""
    provider = settings.AGENT_RUN_PROGRESS_REVIEW_PROVIDER
    # A provider with Decisions always uses its one Decisions model.
    if decisions_model := DECISIONS_MODELS.get(provider):
        return resolve_decision_model(provider, decisions_model)
    # Structured output can need one retry after an invalid verdict.
    return resolve_catalog_model(provider, settings.AGENT_RUN_PROGRESS_REVIEW_MODEL, max_steps=2)


def resolve_model_context_budget(resolved_model: ResolvedModel) -> ModelContextBudget:
    """Resolve calibrated context accounting for catalog and Azure deployment models."""
    if resolved_model.provider == PROVIDER_AZURE:
        return ModelContextBudget(
            context_window=settings.AZURE_OPENAI_CONTEXT_WINDOW,
            chars_per_token=settings.AZURE_OPENAI_CHARS_PER_TOKEN,
        )
    info = _require_active(resolved_model.provider, resolved_model.model)
    return ModelContextBudget(
        context_window=info.context_window,
        chars_per_token=info.chars_per_token,
    )
