# apps/api/tests/utils/test_isolated_service.py

"""How failures of an isolated service's transport reach its callers."""

import httpx2
import pytest
from pydantic import SecretStr

from utils import isolated_service
from utils.isolated_service import IsolatedService, IsolatedServiceError, post_isolated_operation


async def test_transport_failures_tell_a_busy_service_from_an_unreachable_one(
    monkeypatch: pytest.MonkeyPatch,
):
    service = IsolatedService("test service", "http://service.test", "none", SecretStr(""))
    client_type = httpx2.AsyncClient

    async def failure(handler) -> str:
        monkeypatch.setattr(
            isolated_service.httpx,
            "AsyncClient",
            lambda **_: client_type(transport=httpx2.MockTransport(handler)),
        )
        with pytest.raises(IsolatedServiceError) as error:
            await post_isolated_operation(service, {"timeout_seconds": 1}, request_seconds=1)
        return error.value.code

    def raises(error: type[httpx2.HTTPError]):
        def handler(_request: httpx2.Request) -> httpx2.Response:
            raise error("failed")

        return handler

    # Cloud Run answers 429 with plain text when every instance is in use. No time is left to retry.
    assert await failure(lambda _: httpx2.Response(429, text="Rate exceeded.")) == "busy"
    assert await failure(raises(httpx2.ReadTimeout)) == "busy"
    assert await failure(raises(httpx2.ConnectError)) == "unavailable"


async def test_a_refused_request_is_retried_only_while_the_work_can_still_finish(
    monkeypatch: pytest.MonkeyPatch,
):
    service = IsolatedService("test service", "http://service.test", "none", SecretStr(""))
    client_type = httpx2.AsyncClient
    clock = [0.0]
    started_at: list[float] = []
    refusals = 2

    def handler(_request: httpx2.Request) -> httpx2.Response:
        started_at.append(clock[0])
        if len(started_at) <= refusals:
            return httpx2.Response(429, text="Rate exceeded.")
        return httpx2.Response(200, json={"ok": True})

    async def sleep(seconds: float) -> None:
        clock[0] += seconds

    monkeypatch.setattr(isolated_service.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(isolated_service.asyncio, "sleep", sleep)
    monkeypatch.setattr(
        isolated_service.httpx,
        "AsyncClient",
        lambda **_: client_type(transport=httpx2.MockTransport(handler)),
    )
    payload = {"timeout_seconds": 30}

    assert await post_isolated_operation(service, payload, request_seconds=60) == {"ok": True}
    assert len(started_at) == 3

    clock[0], refusals = 0.0, 1_000
    started_at.clear()
    with pytest.raises(IsolatedServiceError) as error:
        await post_isolated_operation(service, payload, request_seconds=60)
    assert error.value.code == "busy"
    assert len(started_at) > 3
    assert max(started_at) <= 30
