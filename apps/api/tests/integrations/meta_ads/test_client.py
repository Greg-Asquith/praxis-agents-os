# apps/api/tests/integrations/meta_ads/test_client.py

"""Checks Meta transport boundaries, retry policy, and safe errors."""

import hashlib
import hmac
import logging
from unittest.mock import AsyncMock
from urllib.parse import parse_qs

import httpx2
import pytest
from pydantic import SecretStr

from core.exceptions.integration import (
    IntegrationAuthError,
    IntegrationConnectionError,
    IntegrationError,
    IntegrationFailureDisposition,
    IntegrationRateLimitError,
    IntegrationReportTooLargeError,
    IntegrationValidationError,
)
from core.settings import settings
from integrations.meta_ads import throttle
from integrations.meta_ads.client import (
    META_GRAPH_API_VERSION,
    MetaAdsClient,
    MetaErrorFacts,
    ad_account_path,
    meta_error_facts,
    normalize_ad_account_id,
)
from services.integrations.http import IntegrationRequestPolicy
from tests.integrations.meta_ads.support import TOKEN, static_token

READ = IntegrationRequestPolicy.READ
MUTATION = IntegrationRequestPolicy.MUTATION


@pytest.mark.parametrize("configured", [False, True])
async def test_bearer_and_optional_proof_stay_out_of_logs(configured, caplog) -> None:
    requests = []
    secret = SecretStr("test-meta-app-secret") if configured else None
    proof = hmac.new(b"test-meta-app-secret", TOKEN.encode(), hashlib.sha256).hexdigest()

    def handler(request):
        requests.append(request)
        return httpx2.Response(
            200,
            json={"id": "700"},
            headers={"X-Business-Use-Case-Usage": '{"900":[{"call_count":5}]}'},
            request=request,
        )

    caplog.set_level(logging.DEBUG)
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        client = MetaAdsClient(static_token, app_secret=secret, client=http)
        assert await client.graph_get("me", operation="identity", policy=READ) == {"id": "700"}

    assert requests[0].headers["Authorization"] == f"Bearer {TOKEN}"
    assert requests[0].url.path == f"/{META_GRAPH_API_VERSION}/me"
    assert TOKEN not in str(requests[0].url)
    assert requests[0].url.params.get("appsecret_proof") == (proof if configured else None)
    assert TOKEN not in caplog.text
    assert proof not in caplog.text


async def test_revoked_token_code_maps_to_auth_error_with_safe_details() -> None:
    def handler(request):
        return httpx2.Response(
            400,
            json={"error": {"code": 190, "message": TOKEN * 100, "fbtrace_id": "trace-123"}},
            request=request,
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        with pytest.raises(IntegrationAuthError) as failure:
            await MetaAdsClient(static_token, client=http).graph_get(
                "me", operation="identity", policy=READ
            )
    assert "trace-123" in str(failure.value)
    assert TOKEN not in str(failure.value)


@pytest.mark.parametrize(
    ("error", "error_code"),
    [
        ({"code": 10}, "meta_ads_app_not_permitted"),
        ({"code": 200, "error_subcode": 1815}, "meta_ads_permission_denied"),
        ({"code": 100, "error_subcode": 33}, "meta_ads_object_unavailable"),
    ],
)
async def test_access_refusals_stay_distinct_with_safe_facts(error, error_code) -> None:
    def handler(request):
        body = {**error, "message": TOKEN, "fbtrace_id": "trace-9"}
        return httpx2.Response(400, json={"error": body}, request=request)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        with pytest.raises(IntegrationError) as failure:
            await MetaAdsClient(static_token, client=http).graph_get(
                "act_1/adspixels", operation="list_pixels", policy=READ
            )

    assert failure.value.error_code == error_code
    assert meta_error_facts(failure.value) == MetaErrorFacts(
        code=error["code"], subcode=error.get("error_subcode"), trace="trace-9"
    )
    assert TOKEN not in str(failure.value)


@pytest.mark.parametrize(
    ("message", "configured", "guidance"),
    [
        ("Invalid appsecret_proof provided in the API argument", True, "different Meta app"),
        (
            "API calls from the server require an appsecret_proof argument",
            False,
            "administrator to add the app secret",
        ),
    ],
)
async def test_app_secret_mismatches_explain_operator_action(message, configured, guidance) -> None:
    def handler(request):
        return httpx2.Response(
            400, json={"error": {"code": 100, "message": message}}, request=request
        )

    secret = SecretStr("test-app-secret") if configured else None
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        with pytest.raises(IntegrationValidationError, match=guidance):
            await MetaAdsClient(static_token, app_secret=secret, client=http).graph_get(
                "me", operation="identity", policy=READ
            )


@pytest.mark.parametrize(
    "code",
    [
        1,
    ],
)
async def test_retryable_graph_codes_use_shared_bounded_retries(code, monkeypatch) -> None:
    attempts = []
    sleep = AsyncMock()
    monkeypatch.setattr("services.integrations.http.asyncio.sleep", sleep)
    monkeypatch.setattr(settings, "INTEGRATIONS_HTTP_RETRY_MAX_ATTEMPTS", 2)

    def handler(request):
        attempts.append(request)
        return httpx2.Response(
            400,
            json={"error": {"code": code}},
            headers={"Retry-After": "1"},
            request=request,
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        with pytest.raises(IntegrationConnectionError):
            await MetaAdsClient(static_token, client=http).graph_get(
                "me", operation="identity", policy=READ
            )
    assert len(attempts) == 2
    sleep.assert_awaited_once_with(1.0)


@pytest.mark.parametrize(
    "next_url",
    [
        "https://example.com/me?after=2",
        "http://graph.facebook.com/me?after=2",
        f"https://graph.facebook.com/{META_GRAPH_API_VERSION}/other?after=2",
        f"https://user@graph.facebook.com/{META_GRAPH_API_VERSION}/me/adaccounts?after=2",
    ],
)
async def test_paging_rejects_untrusted_next_urls(next_url) -> None:
    requests = []

    def handler(request):
        requests.append(request)
        return httpx2.Response(
            200, json={"data": [], "paging": {"next": next_url}}, request=request
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        with pytest.raises(IntegrationValidationError):
            await MetaAdsClient(static_token, client=http).graph_get_paged(
                "me/adaccounts", operation="accounts", policy=READ
            )
    assert len(requests) == 1


async def test_paging_never_forwards_tokens_or_proofs_from_next() -> None:
    requests = []

    def handler(request):
        requests.append(request)
        payload = {"data": []}
        if len(requests) == 1:
            payload["paging"] = {
                "next": f"https://graph.facebook.com/{META_GRAPH_API_VERSION}/me/adaccounts?after=2&access_token=foreign&appsecret_proof=foreign-proof"
            }
        return httpx2.Response(200, json=payload, request=request)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        await MetaAdsClient(static_token, client=http).graph_get_paged(
            "me/adaccounts", operation="accounts", policy=READ
        )
    assert len(requests) == 2
    assert requests[1].url.params["after"] == "2"
    assert "access_token" not in requests[1].url.params
    assert "appsecret_proof" not in requests[1].url.params


@pytest.mark.parametrize(
    "value",
    [
        "",
        "act_",
    ],
)
def test_invalid_account_ids_are_rejected(value) -> None:
    with pytest.raises(IntegrationValidationError):
        normalize_ad_account_id(value)
    with pytest.raises(IntegrationValidationError):
        ad_account_path(value)


async def test_redirect_does_not_forward_bearer() -> None:
    requests = []

    def handler(request):
        requests.append(request)
        return httpx2.Response(302, headers={"Location": "https://example.com/"}, request=request)

    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler), follow_redirects=True
    ) as http:
        with pytest.raises(IntegrationValidationError):
            await MetaAdsClient(static_token, client=http).graph_get(
                "me", operation="identity", policy=READ
            )
    assert len(requests) == 1


@pytest.mark.parametrize("code", [4, 1])
@pytest.mark.parametrize(
    "trace_content",
    [
        "reference",
        "token",
    ],
)
async def test_exhausted_retries_keep_safe_trace_without_request_secrets(
    monkeypatch, caplog, code, trace_content
) -> None:
    secret = "test-meta-app-secret"
    proof = hmac.new(secret.encode(), TOKEN.encode(), hashlib.sha256).hexdigest()
    trace = {"reference": "trace-final", "token": TOKEN, "proof": proof, "secret": secret}[
        trace_content
    ]
    monkeypatch.setattr(settings, "INTEGRATIONS_HTTP_RETRY_MAX_ATTEMPTS", 2)
    monkeypatch.setattr("services.integrations.http.asyncio.sleep", AsyncMock())
    caplog.set_level(logging.DEBUG)

    def handler(request):
        return httpx2.Response(
            400,
            json={"error": {"code": code, "fbtrace_id": trace, "message": TOKEN}},
            request=request,
        )

    expected = IntegrationRateLimitError if code == 4 else IntegrationConnectionError
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        with pytest.raises(expected) as failure:
            await MetaAdsClient(static_token, app_secret=SecretStr(secret), client=http).graph_get(
                "me", operation="identity", policy=READ
            )
    assert ("trace-final" if trace_content == "reference" else "[redacted]") in str(failure.value)
    assert failure.value.original_error is None
    for sensitive in (TOKEN, secret, proof):
        assert sensitive not in str(failure.value)
        assert sensitive not in failure.value.user_message
        assert sensitive not in caplog.text


@pytest.mark.parametrize(
    "code",
    [
        4,
        17,
    ],
)
async def test_throttle_codes_fail_without_retry_and_include_wait(code, monkeypatch) -> None:
    requests = []
    sleep = AsyncMock()
    monkeypatch.setattr("services.integrations.http.asyncio.sleep", sleep)

    def handler(request):
        requests.append(request)
        return httpx2.Response(
            400,
            json={"error": {"code": code, "fbtrace_id": "trace-throttle", "is_transient": True}},
            headers={
                "X-Business-Use-Case-Usage": '{"123":[{"estimated_time_to_regain_access":2}]}',
                "X-FB-Ads-Insights-Throttle": '{"acc_id_util_pct":100}',
            },
            request=request,
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        with pytest.raises(IntegrationRateLimitError, match="2 minutes") as caught:
            await MetaAdsClient(static_token, client=http).graph_get(
                "act_123/insights", operation="run_insights", policy=READ
            )
    assert len(requests) == 1
    sleep.assert_not_awaited()
    assert caught.value.failure_disposition == IntegrationFailureDisposition.REJECTED
    assert caught.value.user_message.count("trace-throttle") == 1
    with pytest.raises(IntegrationRateLimitError):
        throttle.ensure_account_available("123", operation="run_insights")


async def test_background_post_retries_read_with_bearer_and_computed_proof(
    monkeypatch, caplog
) -> None:
    requests = []
    secret = "test-app-secret"
    proof = hmac.new(secret.encode(), TOKEN.encode(), hashlib.sha256).hexdigest()
    sleep = AsyncMock()
    monkeypatch.setattr("services.integrations.http.asyncio.sleep", sleep)
    caplog.set_level(logging.DEBUG)

    def handler(request):
        requests.append(request)
        return httpx2.Response(
            400 if len(requests) == 1 else 200,
            json={"error": {"code": 2}} if len(requests) == 1 else {"report_run_id": "456"},
            headers={"Retry-After": "1"},
            request=request,
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        result = await MetaAdsClient(
            static_token, app_secret=SecretStr(secret), client=http
        ).graph_post(
            "act_123/insights",
            data={"fields": "spend", "access_token": "foreign", "appsecret_proof": "foreign"},
            operation="run_insights",
            policy=READ,
        )
    assert result == {"report_run_id": "456"}
    assert len(requests) == 2
    sleep.assert_awaited_once_with(1.0)
    for request in requests:
        assert request.method == "POST"
        assert request.headers["Authorization"] == f"Bearer {TOKEN}"
        assert dict(request.url.params) == {"appsecret_proof": proof}
        assert parse_qs(request.content.decode()) == {"fields": ["spend"]}
    for sensitive in (TOKEN, secret, proof, "foreign"):
        assert sensitive not in caplog.text


@pytest.mark.parametrize(
    "method",
    [
        "GET",
    ],
)
async def test_response_stream_stops_at_byte_limit_without_retry(method, monkeypatch) -> None:
    consumed = []
    sleep = AsyncMock()
    monkeypatch.setattr("services.integrations.http.asyncio.sleep", sleep)

    class ReportStream(httpx2.AsyncByteStream):
        async def __aiter__(self):
            for chunk in (b'{"data":', b'"too big"', b"}"):
                consumed.append(chunk)
                yield chunk

    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(lambda request: httpx2.Response(200, stream=ReportStream()))
    ) as http:
        client = MetaAdsClient(static_token, client=http)
        with pytest.raises(IntegrationReportTooLargeError, match="file size limit"):
            if method == "GET":
                await client.graph_get(
                    "act_123/insights", operation="run_insights", policy=READ, max_response_bytes=10
                )
            else:
                await client.graph_post(
                    "act_123/insights",
                    data={},
                    operation="run_insights",
                    policy=READ,
                    max_response_bytes=10,
                )
    assert len(consumed) == 2
    sleep.assert_not_awaited()


@pytest.mark.parametrize(
    "trace_kind",
    [
        "safe",
        "token",
    ],
)
@pytest.mark.parametrize("long_message", [False, True])
async def test_insights_validation_retains_redacted_reference(trace_kind, long_message):
    secret = "test-app-secret"
    proof = hmac.new(secret.encode(), TOKEN.encode(), hashlib.sha256).hexdigest()
    trace = {
        "safe": "trace-validation",
        "token": TOKEN,
        "secret": secret,
        "proof": proof,
        "invalid": "unsafe\ntrace",
        "oversized": "x" * 129,
    }[trace_kind]
    message = f"Unknown field. {TOKEN} {secret} {proof} " + (
        "detail " * 200 if long_message else ""
    )
    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(
            lambda request: httpx2.Response(
                400,
                json={
                    "error": {
                        "code": 100,
                        "message": message,
                        "fbtrace_id": trace,
                    }
                },
            )
        )
    ) as http:
        with pytest.raises(IntegrationValidationError) as caught:
            await MetaAdsClient(static_token, app_secret=SecretStr(secret), client=http).graph_get(
                "act_123/insights", operation="run_insights", policy=READ
            )
    error = caught.value
    assert error.error_code == "meta_ads_invalid_insights"
    assert error.user_message.startswith("Unknown field.")
    assert len(error.user_message) <= 1000
    assert error.original_error is None
    if trace_kind in {"invalid", "oversized"}:
        assert "Reference:" not in error.user_message
    else:
        expected = "trace-validation" if trace_kind == "safe" else "[redacted]"
        assert error.user_message.endswith(f"Reference: {expected}")
    for sensitive in (TOKEN, secret, proof):
        assert sensitive not in str(error)


@pytest.mark.parametrize(
    "multipart,response",
    [
        (True, httpx2.Response(503, json={"error": {"code": 2}})),
        (False, httpx2.Response(200, content=b"not json")),
    ],
)
async def test_mutations_are_sent_once_and_unclear_replies_are_ambiguous(
    multipart, response, monkeypatch
) -> None:
    requests = []
    monkeypatch.setattr("services.integrations.http.asyncio.sleep", AsyncMock())

    def handler(request):
        requests.append(request)
        return response

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        client = MetaAdsClient(static_token, client=http)
        with pytest.raises((IntegrationConnectionError, IntegrationValidationError)) as caught:
            if multipart:
                await client.graph_post_form(
                    "act_123/adimages",
                    data={"name": "hero"},
                    files={"filename": ("hero.png", b"png", "image/png")},
                    operation="upload_image",
                )
            else:
                await client.graph_post(
                    "456",
                    data={"status": "PAUSED"},
                    operation="update_status",
                    policy=IntegrationRequestPolicy.MUTATION,
                )
    assert len(requests) == 1
    assert caught.value.failure_disposition == IntegrationFailureDisposition.AMBIGUOUS
    if multipart:
        assert requests[0].headers["Content-Type"].startswith("multipart/form-data")


def _refusal(request, **error):
    body = {"error": {"fbtrace_id": "trace", **error}}
    return httpx2.Response(400, json=body, request=request)


async def test_a_change_refused_for_following_too_soon_is_sent_again_after_metas_wait(monkeypatch):
    waits, replies = [], [True, False]

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr("integrations.meta_ads.client.asyncio.sleep", sleep)

    def handler(request):
        if replies.pop(0):
            return _refusal(request, code=613, error_subcode=4841018)
        return httpx2.Response(200, json={"success": True}, request=request)

    async def send(*, wait=True):
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
            client = MetaAdsClient(static_token, client=http, wait_between_edits=wait)
            return await client.graph_post(
                "8", data={"name": "New"}, operation="update", policy=MUTATION
            )

    assert await send() == {"success": True}
    assert waits == [31]

    replies.extend([True, True, True])
    with pytest.raises(IntegrationRateLimitError, match="613/4841018"):
        await send()
    assert waits == [31, 31, 45]

    # An approval card's checks don't hold the card up.
    replies.append(True)
    with pytest.raises(IntegrationRateLimitError):
        await send(wait=False)
    assert waits == [31, 31, 45]


async def test_an_hourly_budget_limit_is_not_waited_for(monkeypatch):
    sleep = AsyncMock()
    monkeypatch.setattr("integrations.meta_ads.client.asyncio.sleep", sleep)
    transport = httpx2.MockTransport(
        lambda request: _refusal(request, code=613, error_subcode=1487632)
    )
    async with httpx2.AsyncClient(transport=transport) as http:
        with pytest.raises(IntegrationRateLimitError, match="in an hour"):
            await MetaAdsClient(static_token, client=http, wait_between_edits=True).graph_post(
                "8", data={"daily_budget": "100"}, operation="update", policy=MUTATION
            )
    sleep.assert_not_awaited()


async def test_a_dry_run_refused_for_a_retired_interest_names_metas_alternative():
    listed = (
        '[{"deprecated_interest_id":"1","deprecated_interest_name":"Arduino",'
        '"alternative_interest_id":"2","alternative_interest_name":"Computers"}]'
    )
    message = f"Please update the targeting spec. Relevant alternative options: {listed}"
    transport = httpx2.MockTransport(
        lambda request: _refusal(request, code=100, error_user_msg=message)
    )
    async with httpx2.AsyncClient(transport=transport) as http:
        with pytest.raises(IntegrationValidationError) as failure:
            await MetaAdsClient(static_token, client=http).graph_post(
                "8", data={}, operation="validate_update", policy=READ
            )
    text = failure.value.user_message
    assert "Arduino" in text and "suggests Computers" in text
    assert "deprecated_interest" not in text
