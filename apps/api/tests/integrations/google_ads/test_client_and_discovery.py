# apps/api/tests/integrations/google_ads/test_client_and_discovery.py

"""Google Ads client routing and resource discovery contracts."""

import httpx2
import pytest

from core.exceptions.integration import (
    IntegrationError,
    IntegrationFailureDisposition,
    IntegrationPermissionError,
    IntegrationValidationError,
)
from integrations.google_ads.client import GoogleAdsClient
from integrations.google_ads.discover_resources import discover_google_ads_resources
from services.integrations.http import IntegrationRequestPolicy
from tests.integrations.google_ads.support import (
    _DiscoveryClient,
    _DuplicateRouteDiscoveryClient,
    _static_token,
)


async def test_client_sends_login_customer_id_and_no_developer_token() -> None:
    seen_headers: list[httpx2.Headers] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen_headers.append(request.headers)
        return httpx2.Response(200, json={"results": []}, request=request)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http_client:
        client = GoogleAdsClient(
            _static_token,
            client=http_client,
        )
        await client.post(
            "customers/333/googleAds:searchStream",
            operation="report",
            policy=IntegrationRequestPolicy.READ,
            login_customer_id="111-111-1111",
            json={"query": "SELECT campaign.id FROM campaign"},
        )

    assert seen_headers[0]["login-customer-id"] == "1111111111"
    assert "developer-token" not in seen_headers[0]


@pytest.mark.parametrize(
    "failure",
    [
        "connect",
        "read_timeout",
    ],
)
async def test_google_ads_mutation_ambiguous_or_retryable_failures_attempt_once(
    failure: str,
) -> None:
    attempts = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal attempts
        attempts += 1
        if failure == "connect":
            raise httpx2.ConnectError("connect failed", request=request)
        if failure == "read_timeout":
            raise httpx2.ReadTimeout("response timed out", request=request)
        return httpx2.Response(int(failure), request=request)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http_client:
        client = GoogleAdsClient(
            _static_token,
            client=http_client,
        )
        with pytest.raises(IntegrationError):
            await client.post(
                "customers/333/campaigns:mutate",
                operation="update_campaign_status",
                policy=IntegrationRequestPolicy.MUTATION,
                json={"operations": []},
            )

    assert attempts == 1


async def test_google_ads_mutation_retries_exactly_once_after_auth_rejection() -> None:
    attempts = 0
    forces: list[bool] = []

    async def token(force: bool) -> str:
        forces.append(force)
        return "fresh" if force else "stale"

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal attempts
        attempts += 1
        return httpx2.Response(401 if attempts == 1 else 200, json={}, request=request)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http_client:
        client = GoogleAdsClient(
            token,
            client=http_client,
        )
        await client.post(
            "customers/333/campaigns:mutate",
            operation="update_campaign_status",
            policy=IntegrationRequestPolicy.MUTATION,
            json={"operations": []},
        )

    assert attempts == 2
    assert forces == [False, True]


async def test_unapproved_cloud_project_says_how_to_fix_it_without_retrying() -> None:
    attempts = 0
    forces: list[bool] = []

    async def token(force: bool) -> str:
        forces.append(force)
        return "token"

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal attempts
        attempts += 1
        return httpx2.Response(
            403,
            json=[
                {
                    "error": {
                        "code": 403,
                        "status": "PERMISSION_DENIED",
                        "details": [
                            {
                                "errors": [
                                    {
                                        "errorCode": {
                                            "authorizationError": (
                                                "CLOUD_PROJECT_NOT_APPROVED_FOR_PRODUCTION"
                                            )
                                        },
                                        "message": "The Google Cloud project is not approved.",
                                    }
                                ]
                            }
                        ],
                    }
                }
            ],
            request=request,
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http_client:
        client = GoogleAdsClient(token, client=http_client)
        with pytest.raises(IntegrationPermissionError) as exc_info:
            await client.post(
                "customers/333/googleAds:searchStream",
                operation="run_report",
                policy=IntegrationRequestPolicy.READ,
                json={"query": "SELECT campaign.id FROM campaign"},
            )

    assert exc_info.value.error_code == "cloud_project_not_approved"
    assert "apply for Explorer access" in exc_info.value.user_message
    assert attempts == 1
    assert forces == [False]


async def test_a_refused_request_logs_googles_reason_without_the_token(caplog) -> None:
    reason = "The following field must be present in SELECT clause: 'campaign.status'."
    failure = {"error": {"code": 400, "details": [{"errors": [{"message": reason}]}]}}

    async def token(_force: bool) -> str:
        return "secret-access-token"

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(400, json=[failure], request=request)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http_client:
        with pytest.raises(IntegrationValidationError):
            await GoogleAdsClient(token, client=http_client).post(
                "customers/333/googleAds:searchStream",
                operation="read_campaign_asset_uses",
                policy=IntegrationRequestPolicy.READ,
                json={"query": "SELECT asset.id FROM campaign_asset"},
            )

    (record,) = [item for item in caplog.records if item.name == "integrations.google_ads.client"]
    assert record.operation == "read_campaign_asset_uses"
    assert reason in record.reason
    assert "secret-access-token" not in str(vars(record))


async def test_google_ads_malformed_mutation_response_is_ambiguous() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=b"not-json", request=request)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http_client:
        client = GoogleAdsClient(
            _static_token,
            client=http_client,
        )
        with pytest.raises(IntegrationValidationError) as exc_info:
            await client.post(
                "customers/333/campaigns:mutate",
                operation="update_campaign_status",
                policy=IntegrationRequestPolicy.MUTATION,
                json={"operations": []},
            )

    assert exc_info.value.failure_disposition is IntegrationFailureDisposition.AMBIGUOUS


async def test_discovery_preserves_root_routing_and_immediate_parent() -> None:
    client = _DiscoveryClient()
    resources = await discover_google_ads_resources(
        client,
        principal_email="agent@example.iam.gserviceaccount.com",
    )
    by_id = {resource.external_id: resource for resource in resources}

    assert by_id["111"].parent_external_id is None
    assert by_id["222"].parent_external_id == "111"
    assert by_id["333"].parent_external_id == "222"
    assert by_id["333"].permissions_metadata["login_customer_id"] == "111"
    assert by_id["333"].permissions_metadata["level"] == 2
    assert by_id["333"].permissions_metadata["time_zone"] == "Europe/London"
    assert by_id["111"].writable is False
    assert by_id["222"].writable is False
    assert by_id["333"].writable is True
    assert {call["login_customer_id"] for call in client.calls} == {"111"}
    access_queries = [call for call in client.calls if "customer_user_access" in call["query"]]
    assert [call["path"] for call in access_queries] == ["customers/111/googleAds:searchStream"]
    hierarchy_queries = [
        call for call in client.calls if "customer_user_access" not in call["query"]
    ]
    assert [call["path"] for call in hierarchy_queries] == [
        "customers/111/googleAds:searchStream",
        "customers/222/googleAds:searchStream",
    ]


async def test_discovery_keeps_accounts_read_only_for_read_only_manager_role() -> None:
    resources = await discover_google_ads_resources(
        _DiscoveryClient(manager_access_role="READ_ONLY"),
        principal_email="agent@example.iam.gserviceaccount.com",
    )
    by_id = {resource.external_id: resource for resource in resources}

    assert by_id["333"].writable is False
    assert by_id["333"].permissions_metadata["access_role"] == "READ_ONLY"


async def test_discovery_prefers_writable_manager_route_for_duplicate_account() -> None:
    resources = await discover_google_ads_resources(
        _DuplicateRouteDiscoveryClient(),
        principal_email="agent@example.iam.gserviceaccount.com",
    )
    by_id = {resource.external_id: resource for resource in resources}

    assert by_id["333"].writable is True
    assert by_id["333"].permissions_metadata["login_customer_id"] == "111"
