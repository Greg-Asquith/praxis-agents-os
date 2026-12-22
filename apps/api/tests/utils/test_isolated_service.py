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
            await post_isolated_operation(service, {}, request_seconds=1)
        return error.value.code

    def raises(error: type[httpx2.HTTPError]):
        def handler(_request: httpx2.Request) -> httpx2.Response:
            raise error("failed")

        return handler

    # Cloud Run answers 429 with plain text when every instance is in use.
    assert await failure(lambda _: httpx2.Response(429, text="Rate exceeded.")) == "busy"
    assert await failure(raises(httpx2.ReadTimeout)) == "busy"
    assert await failure(raises(httpx2.ConnectError)) == "unavailable"
