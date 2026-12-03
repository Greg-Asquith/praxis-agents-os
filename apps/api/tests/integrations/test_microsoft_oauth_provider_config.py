# apps/api/tests/integrations/test_microsoft_oauth_provider_config.py

"""OAuth wire-contract coverage shared by the Microsoft provider packages."""

import json
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx2
import pytest
from google.auth.exceptions import TransportError
from pydantic import SecretStr, ValidationError

from core.exceptions.integration import (
    IntegrationAuthError,
    IntegrationCredentialUnavailableError,
    IntegrationNotFoundError,
    IntegrationPermissionError,
    IntegrationValidationError,
)
from core.settings import settings
from integrations.outlook_calendar import PROVIDER as CALENDAR_PROVIDER
from integrations.outlook_calendar.settings import outlook_calendar_settings
from integrations.outlook_mail import PROVIDER as MAIL_PROVIDER
from integrations.outlook_mail.settings import OutlookMailSettings, outlook_mail_settings
from integrations.sharepoint import PROVIDER as SHAREPOINT_PROVIDER
from integrations.sharepoint.settings import sharepoint_settings
from services.integrations.microsoft_graph import graph_response_error
from services.integrations.oauth import (
    build_authorization_url,
    exchange_authorization_code,
    refresh_authorization_token,
)
from services.integrations.oauth.utils import code_challenge
from services.integrations.plugin import PROVIDER_PLUGINS, IntegrationProviderPlugin
from services.integrations.providers_view import is_auth_mode_configured

TENANT_ID = "b2c4d170-11e8-43a7-943e-a758a11b48d4"
REDIRECT_URI = "https://app.example.test/integrations/oauth/callback"
PROVIDERS = (
    ("outlook_mail", MAIL_PROVIDER, outlook_mail_settings, "OUTLOOK_MAIL"),
    ("outlook_calendar", CALENDAR_PROVIDER, outlook_calendar_settings, "OUTLOOK_CALENDAR"),
    ("sharepoint", SHAREPOINT_PROVIDER, sharepoint_settings, "SHAREPOINT"),
)


@pytest.fixture
def microsoft_oauth_plugins(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    original = dict(PROVIDER_PLUGINS)
    monkeypatch.setattr(settings, "INTEGRATIONS_OAUTH_REDIRECT_URI", REDIRECT_URI)
    for provider_key, provider, provider_settings, prefix in PROVIDERS:
        PROVIDER_PLUGINS[provider_key] = provider
        monkeypatch.setattr(
            provider_settings, f"{prefix}_OAUTH_CLIENT_ID", f"{provider_key}-client"
        )
        monkeypatch.setattr(
            provider_settings,
            f"{prefix}_OAUTH_CLIENT_SECRET",
            SecretStr(f"{provider_key}-secret"),
        )
        monkeypatch.setattr(provider_settings, f"{prefix}_OAUTH_TENANT", "")
        monkeypatch.setattr(provider_settings, f"{prefix}_OAUTH_CREDENTIAL", "client_secret")
    yield
    PROVIDER_PLUGINS.clear()
    PROVIDER_PLUGINS.update(original)


@pytest.mark.parametrize("tenant", [TENANT_ID])
@pytest.mark.parametrize("provider_key,provider,provider_settings,prefix", PROVIDERS[:1])
def test_microsoft_authorization_url_has_the_exact_provider_contract(
    microsoft_oauth_plugins: None,
    monkeypatch: pytest.MonkeyPatch,
    tenant: str,
    provider_key: str,
    provider: IntegrationProviderPlugin,
    provider_settings: object,
    prefix: str,
) -> None:
    monkeypatch.setattr(settings, "MICROSOFT_GRAPH_TENANT", tenant)

    url = build_authorization_url(
        provider.manifest,
        state="state",
        code_verifier="verifier",
    )
    parsed = urlparse(url)
    query = parse_qs(parsed.query)

    assert parsed.path == f"/{tenant}/oauth2/v2.0/authorize"
    assert query == {
        "client_id": [f"{provider_key}-client"],
        "code_challenge": [code_challenge("verifier")],
        "code_challenge_method": ["S256"],
        "prompt": ["select_account"],
        "redirect_uri": [REDIRECT_URI],
        "response_mode": ["query"],
        "response_type": ["code"],
        "scope": [" ".join(provider.manifest.oauth_scopes)],
        "state": ["state"],
    }


@pytest.mark.parametrize("provider_key,provider,provider_settings,prefix", PROVIDERS[:1])
def test_package_tenant_override_wins_for_each_microsoft_provider(
    microsoft_oauth_plugins: None,
    monkeypatch: pytest.MonkeyPatch,
    provider_key: str,
    provider: IntegrationProviderPlugin,
    provider_settings: object,
    prefix: str,
) -> None:
    monkeypatch.setattr(settings, "MICROSOFT_GRAPH_TENANT", TENANT_ID)
    monkeypatch.setattr(provider_settings, f"{prefix}_OAUTH_TENANT", "organizations")

    assert provider.oauth_config is not None
    assert "/organizations/" in provider.oauth_config().authorization_url


@pytest.mark.parametrize("tenant", ["common", "not a tenant"])
@pytest.mark.parametrize("provider_key,provider,provider_settings,prefix", PROVIDERS[:1])
def test_each_microsoft_provider_rejects_an_invalid_effective_tenant(
    microsoft_oauth_plugins: None,
    monkeypatch: pytest.MonkeyPatch,
    tenant: str,
    provider_key: str,
    provider: IntegrationProviderPlugin,
    provider_settings: object,
    prefix: str,
) -> None:
    monkeypatch.setattr(settings, "MICROSOFT_GRAPH_TENANT", tenant)

    assert provider.oauth_config is not None
    with pytest.raises(ValueError, match="Microsoft Graph tenant"):
        provider.oauth_config()


@pytest.mark.parametrize("provider_key,provider,provider_settings,prefix", PROVIDERS[:1])
async def test_token_exchange_uses_each_microsoft_application_and_fixture(
    microsoft_oauth_plugins: None,
    monkeypatch: pytest.MonkeyPatch,
    provider_key: str,
    provider: IntegrationProviderPlugin,
    provider_settings: object,
    prefix: str,
) -> None:
    module = __import__(
        "services.integrations.oauth.exchange_authorization_code",
        fromlist=["request_with_retries"],
    )
    fixture_path = Path(__file__).parent / provider_key / "fixtures" / "token_response.json"
    fixture = json.loads(fixture_path.read_text())
    sent: dict[str, object] = {}

    class Response:
        def json(self) -> dict[str, object]:
            return fixture

    async def request_with_retries(method: str, url: str, **kwargs):
        sent.update({"method": method, "url": url, **kwargs})
        return Response()

    monkeypatch.setattr(settings, "MICROSOFT_GRAPH_TENANT", TENANT_ID)
    monkeypatch.setattr(module, "request_with_retries", request_with_retries)

    result = await exchange_authorization_code(
        provider_key=provider_key,
        code="authorization-code",
        code_verifier="verifier",
    )

    assert result == fixture
    assert sent["url"] == f"https://login.microsoftonline.com/{TENANT_ID}/oauth2/v2.0/token"
    assert sent["data"] == {
        "client_id": f"{provider_key}-client",
        "client_secret": f"{provider_key}-secret",
        "code": "authorization-code",
        "code_verifier": "verifier",
        "grant_type": "authorization_code",
        "redirect_uri": REDIRECT_URI,
    }


async def test_federated_package_sends_a_fresh_google_id_token_and_no_secret(
    microsoft_oauth_plugins: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exchange_module = __import__(
        "services.integrations.oauth.exchange_authorization_code",
        fromlist=["request_with_retries"],
    )
    metadata_module = __import__("core.cloud_identity.gcp_metadata", fromlist=["id_token"])
    sent: list[dict[str, str]] = []
    audiences: list[str] = []

    class Response:
        def json(self) -> dict[str, str]:
            return {"access_token": "access-token"}

    async def request_with_retries(method: str, url: str, **kwargs):
        sent.append(kwargs["data"])
        return Response()

    def fetch_id_token(_request: object, audience: str) -> str:
        audiences.append(audience)
        return f"google-id-token-{len(audiences)}"

    monkeypatch.setattr(settings, "MICROSOFT_GRAPH_TENANT", TENANT_ID)
    monkeypatch.setattr(outlook_mail_settings, "OUTLOOK_MAIL_OAUTH_CLIENT_SECRET", SecretStr(""))
    monkeypatch.setattr(outlook_mail_settings, "OUTLOOK_MAIL_OAUTH_CREDENTIAL", "gcp_federated")
    monkeypatch.setattr(exchange_module, "request_with_retries", request_with_retries)
    monkeypatch.setattr(metadata_module.id_token, "fetch_id_token", fetch_id_token)

    await exchange_authorization_code(
        provider_key="outlook_mail",
        code="authorization-code",
        code_verifier="verifier",
    )
    await refresh_authorization_token(
        provider_key="outlook_mail",
        refresh_token="refresh-token",  # noqa: S106
    )

    assert audiences == ["api://AzureADTokenExchange", "api://AzureADTokenExchange"]
    assert [body["client_assertion"] for body in sent] == [
        "google-id-token-1",
        "google-id-token-2",
    ]
    assert all("client_secret" not in body for body in sent)
    assert is_auth_mode_configured(MAIL_PROVIDER.manifest, "oauth")


async def test_failed_google_id_token_fetch_is_a_credential_error_without_token_text(
    microsoft_oauth_plugins: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    metadata_module = __import__("core.cloud_identity.gcp_metadata", fromlist=["id_token"])

    def fetch_id_token(_request: object, _audience: str) -> str:
        raise TransportError("metadata answered with partial-token-text")

    monkeypatch.setattr(settings, "MICROSOFT_GRAPH_TENANT", TENANT_ID)
    monkeypatch.setattr(outlook_mail_settings, "OUTLOOK_MAIL_OAUTH_CLIENT_SECRET", SecretStr(""))
    monkeypatch.setattr(outlook_mail_settings, "OUTLOOK_MAIL_OAUTH_CREDENTIAL", "gcp_federated")
    monkeypatch.setattr(metadata_module.id_token, "fetch_id_token", fetch_id_token)

    with pytest.raises(IntegrationCredentialUnavailableError) as exc_info:
        await refresh_authorization_token(
            provider_key="outlook_mail",
            refresh_token="refresh-token",  # noqa: S106
        )

    assert "partial-token-text" not in str(exc_info.value)
    assert exc_info.value.failure_disposition == "not_dispatched"


@pytest.mark.parametrize(
    ("environment", "client_secret"),
    [("production", "outlook-mail-secret"), ("local", "")],
)
def test_federated_credential_rejects_a_client_secret_and_the_local_environment(
    monkeypatch: pytest.MonkeyPatch,
    environment: str,
    client_secret: str,
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", environment)

    with pytest.raises(ValidationError, match="OUTLOOK_MAIL_OAUTH_CREDENTIAL=gcp_federated"):
        OutlookMailSettings(
            _env_file=None,
            OUTLOOK_MAIL_OAUTH_CREDENTIAL="gcp_federated",
            OUTLOOK_MAIL_OAUTH_CLIENT_SECRET=client_secret,
        )


@pytest.mark.parametrize("provider_key", [PROVIDERS[0][0]])
async def test_token_error_fixture_requires_reauthorization(
    microsoft_oauth_plugins: None,
    monkeypatch: pytest.MonkeyPatch,
    provider_key: str,
) -> None:
    from services.integrations import http as http_module

    fixture_path = Path(__file__).parent / provider_key / "fixtures" / "token_error.json"
    fixture = json.loads(fixture_path.read_text())
    async_client_type = httpx2.AsyncClient

    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            400,
            headers={"Content-Type": "application/json"},
            json=fixture,
        )

    monkeypatch.setattr(settings, "MICROSOFT_GRAPH_TENANT", TENANT_ID)
    monkeypatch.setattr(
        http_module.httpx2,
        "AsyncClient",
        lambda: async_client_type(transport=httpx2.MockTransport(handler)),
    )

    with pytest.raises(IntegrationAuthError) as exc_info:
        await refresh_authorization_token(
            provider_key=provider_key,
            refresh_token="refresh-token",  # noqa: S106
        )
    assert exc_info.value.error_code == "reauthorization_required"


@pytest.mark.parametrize(
    ("provider_key", "status", "error_type"),
    [
        ("outlook_mail", 400, IntegrationValidationError),
        ("outlook_calendar", 403, IntegrationPermissionError),
        ("sharepoint", 404, IntegrationNotFoundError),
    ],
)
def test_graph_error_fixtures_use_typed_provider_errors(
    provider_key: str,
    status: int,
    error_type: type[Exception],
) -> None:
    fixture_path = Path(__file__).parent / provider_key / "fixtures" / "graph_error.json"
    response = httpx2.Response(
        status,
        headers={"Content-Type": "application/json"},
        json=json.loads(fixture_path.read_text()),
    )

    error = graph_response_error(
        response,
        provider_key=provider_key,
        operation="discover_resources",
    )

    assert isinstance(error, error_type)
