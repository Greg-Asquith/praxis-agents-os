# apps/api/services/agents/models/domain.py

"""Model-runtime value types: provider constants, catalog/spec records, errors.

The catalog is Python-owned (registry.py). These types describe a single known
model and a fully-resolved model spec ready for the factory to instantiate.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, TypeGuard

from core.exceptions.general import ProblemDetailsError

PROVIDER_ANTHROPIC = "anthropic"
PROVIDER_OPENAI = "openai"
PROVIDER_GOOGLE = "google"
PROVIDER_AZURE = "azure"
PROVIDER_META = "meta"
PROVIDER_MISTRAL = "mistral"
PROVIDER_XAI = "xai"

VERTEX_PARTNER_PROVIDERS = frozenset({PROVIDER_META, PROVIDER_MISTRAL, PROVIDER_XAI})
# The one model each provider's Decisions API serves, on its direct API only.
GEMINI_DECISION_MODEL = "gemini-decision-1"
DECISIONS_MODELS = {PROVIDER_OPENAI: "gpt-6-luna", PROVIDER_GOOGLE: GEMINI_DECISION_MODEL}
ALL_PROVIDERS = frozenset(
    {
        PROVIDER_ANTHROPIC,
        PROVIDER_OPENAI,
        PROVIDER_GOOGLE,
        PROVIDER_AZURE,
        *VERTEX_PARTNER_PROVIDERS,
    }
)

# Fallback step ceiling when an agent does not pin max_steps.
DEFAULT_MAX_STEPS = 20

ModelType = Literal["light", "standard", "powerful", "max"]
ProviderTransport = Literal["direct", "google-cloud"]
PartnerTransport = Literal["chat-completions", "mistral-publisher", "responses"]


class ModelConfigurationError(ProblemDetailsError):
    """Raised when a model cannot be resolved or constructed.

    Covers unknown/deprecated catalog entries, unsupported providers, and missing
    provider credentials. Treated as a server-side configuration fault (500).
    """

    def __init__(self, message: str, *, details: dict[str, Any] | None = None):
        super().__init__(
            message,
            status_code=500,
            title="Model Configuration Error",
            details=details,
        )


class MissingModelCredentialError(ModelConfigurationError):
    """Raised when a selected provider has no configured API credential."""

    error_code = "model_provider_not_configured"

    def __init__(self, *, provider: str, setting: str):
        super().__init__(
            f"No API key is configured for model provider '{provider}'.",
            details={"provider": provider, "setting": setting},
        )


@dataclass(frozen=True)
class ModelInfo:
    """One known model in the Python-owned catalog."""

    provider: str
    model: str
    display_name: str
    context_window: int
    model_type: ModelType
    chars_per_token: float = 4.0
    supports_tools: bool = True
    supports_thinking: bool = False
    supports_vision: bool = False
    supports_structured_output: bool = True
    default_settings: Mapping[str, Any] = field(default_factory=dict)
    deprecated: bool = False
    supports_direct: bool = True
    vertex_model: str | None = None
    partner_transport: PartnerTransport | None = None
    vertex_default_location: str | None = None
    vertex_supported_locations: tuple[str, ...] = ()

    @property
    def qualified_id(self) -> str:
        """Provider-qualified id consumed by Pydantic AI, e.g. 'openai:gpt-6-luna'."""
        return f"{self.provider}:{self.model}"


def has_vertex_model_id(value: str | None) -> TypeGuard[str]:
    """Checks whether a catalog entry has a usable Vertex AI model ID."""
    return bool(value and value.strip())


@dataclass(frozen=True)
class ModelContextBudget:
    """Token-estimation inputs for one resolved runtime model."""

    context_window: int
    chars_per_token: float


@dataclass(frozen=True)
class ResolvedModel:
    """A fully-resolved model spec: which model, merged settings, step ceiling."""

    provider: str
    model: str
    transport_model: str
    settings: Mapping[str, Any]
    max_steps: int
    azure_deployment: str | None = None
    partner_transport: PartnerTransport | None = None
    vertex_project: str | None = None
    vertex_location: str | None = None
    # The region that serves the model, recorded with its usage. None on global endpoints.
    pricing_region: str | None = None

    @property
    def qualified_id(self) -> str:
        return f"{self.provider}:{self.model}"
