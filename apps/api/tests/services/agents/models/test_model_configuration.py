# apps/api/tests/services/agents/models/test_model_configuration.py

"""Transport-aware model settings and credential configuration."""

import pytest
from pydantic import SecretStr

from core.settings import settings
from services.agents.models.domain import (
    PROVIDER_ANTHROPIC,
    PROVIDER_GOOGLE,
    PROVIDER_META,
    PROVIDER_MISTRAL,
    PROVIDER_OPENAI,
    PROVIDER_XAI,
)
from services.agents.models.utils import (
    has_provider_api_key,
    is_provider_configured,
    provider_transport,
)
from tests.support.settings import production_settings


@pytest.mark.parametrize(
    ("provider", "setting", "enabled", "expected_transport"),
    [
        (PROVIDER_OPENAI, None, False, "direct"),
        (PROVIDER_GOOGLE, "GOOGLE_VERTEX_AI", True, "google-cloud"),
        (PROVIDER_ANTHROPIC, "ANTHROPIC_VERTEX_AI", False, "direct"),
        (PROVIDER_META, None, False, "direct"),
        (PROVIDER_MISTRAL, None, False, "google-cloud"),
    ],
)
def test_provider_transport_reports_active_route(
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    setting: str | None,
    enabled: bool,
    expected_transport: str,
) -> None:
    monkeypatch.setattr(settings, "GOOGLE_VERTEX_AI", False)
    monkeypatch.setattr(settings, "ANTHROPIC_VERTEX_AI", False)
    monkeypatch.setattr(settings, "VERTEX_PARTNER_MODELS_ENABLED", False)
    monkeypatch.setattr(settings, "VERTEX_PARTNER_MODELS", [])
    if setting is not None:
        monkeypatch.setattr(settings, setting, enabled)

    assert provider_transport(provider) == expected_transport


def test_meta_uses_vertex_only_when_partner_models_list_meta(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "META_AI_API_KEY", SecretStr("meta-key"))
    monkeypatch.setattr(settings, "VERTEX_PARTNER_MODELS_ENABLED", True)
    monkeypatch.setattr(settings, "VERTEX_PARTNER_MODELS", ["mistral:mistral-small-2503"])
    assert provider_transport(PROVIDER_META) == "direct"
    assert is_provider_configured(PROVIDER_META) is True

    monkeypatch.setattr(settings, "VERTEX_PARTNER_MODELS", ["meta:llama-4-scout"])
    assert provider_transport(PROVIDER_META) == "google-cloud"


@pytest.mark.parametrize("provider", [PROVIDER_META, PROVIDER_MISTRAL, PROVIDER_XAI])
def test_partner_provider_configuration_requires_switch_and_project(
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
) -> None:
    monkeypatch.setattr(settings, "META_AI_API_KEY", None)
    monkeypatch.setattr(settings, "VERTEX_PARTNER_MODELS_ENABLED", False)
    monkeypatch.setattr(settings, "GOOGLE_VERTEX_PROJECT", "vertex-project")
    monkeypatch.setattr(settings, "GCP_PROJECT_ID", None)
    assert is_provider_configured(provider) is False
    assert has_provider_api_key(provider) is False

    monkeypatch.setattr(settings, "VERTEX_PARTNER_MODELS_ENABLED", True)
    monkeypatch.setattr(settings, "VERTEX_PARTNER_MODELS", ["xai:grok-4-20-reasoning"])
    assert is_provider_configured(provider) is (provider == PROVIDER_XAI)

    monkeypatch.setattr(settings, "VERTEX_PARTNER_MODELS", [f"{provider}:any-listed-model"])
    assert is_provider_configured(provider) is True

    monkeypatch.setattr(settings, "GOOGLE_VERTEX_PROJECT", None)
    assert is_provider_configured(provider) is False


@pytest.mark.parametrize(
    ("provider", "switch_setting"),
    [
        (PROVIDER_GOOGLE, "GOOGLE_VERTEX_AI"),
        (PROVIDER_ANTHROPIC, "ANTHROPIC_VERTEX_AI"),
        (PROVIDER_META, "VERTEX_PARTNER_MODELS_ENABLED"),
    ],
)
def test_production_vertex_provider_accepts_deployment_project_fallback(
    provider: str,
    switch_setting: str,
) -> None:
    resolved = production_settings(
        DEFAULT_MODEL_PROVIDER=provider,
        CONVERSATION_NAMING_PROVIDER=provider,
        AGENT_HISTORY_SUMMARY_MODEL_PROVIDER=provider,
        **{
            switch_setting: True,
            "GOOGLE_VERTEX_PROJECT": None,
            "GCP_PROJECT_ID": "deployment-project",
            "GOOGLE_API_KEY": None,
            "ANTHROPIC_API_KEY": None,
            "ANTHROPIC_VERTEX_MODELS": ["claude-haiku-5-5"],
            "VERTEX_PARTNER_MODELS": ["meta:llama-4-scout"],
        },
    )

    assert provider == resolved.DEFAULT_MODEL_PROVIDER


@pytest.mark.parametrize("switch_setting", ["ANTHROPIC_VERTEX_AI", "VERTEX_PARTNER_MODELS_ENABLED"])
def test_vertex_switch_requires_model_list(switch_setting: str) -> None:
    with pytest.raises(ValueError, match=f"{switch_setting}=true requires"):
        production_settings(**{switch_setting: True, "GCP_PROJECT_ID": "deployment-project"})


def test_production_direct_meta_requires_meta_ai_api_key() -> None:
    with pytest.raises(ValueError, match="META_AI_API_KEY"):
        production_settings(DEFAULT_MODEL_PROVIDER=PROVIDER_META, META_AI_API_KEY=None)

    resolved = production_settings(
        DEFAULT_MODEL_PROVIDER=PROVIDER_META,
        META_AI_API_KEY=SecretStr("meta-key"),
    )
    assert resolved.DEFAULT_MODEL_PROVIDER == PROVIDER_META
