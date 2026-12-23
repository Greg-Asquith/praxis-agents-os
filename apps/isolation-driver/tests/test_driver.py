# apps/isolation-driver/tests/test_driver.py

"""Driver request handling: the operation deadline and the HTTP request boundary."""

import http.client
import json
import sys
import threading

import pytest
from driver import transfer
from driver.server import (
    DriverConfig,
    Operation,
    OperationContext,
    OperationError,
    RendererServer,
    handle_request,
)
from driver_testing.plugin import FakeStorage

# Stand-ins for a toolchain's operations: one reads its input, one takes its data inline.
OPERATIONS = {
    "size": Operation(
        validate=lambda arguments: arguments,
        output_count=lambda arguments: 0,
        run=lambda context, arguments: {"size_bytes": context.fetch_input().stat().st_size},
    ),
    "total": Operation(
        validate=lambda arguments: arguments,
        output_count=lambda arguments: 0,
        run=lambda context, arguments: {"total": sum(arguments["values"])},
        input_count=lambda arguments: 0,
    ),
    "count": Operation(
        validate=lambda arguments: arguments,
        output_count=lambda arguments: 0,
        run=lambda context, arguments: {"inputs": len(context.inputs)},
        input_count=lambda arguments: arguments["count"],
        max_inputs=12,
    ),
    "write": Operation(
        validate=lambda arguments: arguments,
        output_count=lambda arguments: 1,
        run=lambda context, arguments: {
            "written": context.output_path(0).write_bytes(b"\0" * arguments["size"])
        },
        input_count=lambda arguments: 0,
    ),
    # Reports the address-space limit its child runs under.
    "child_memory": Operation(
        validate=lambda arguments: arguments,
        output_count=lambda arguments: 0,
        run=lambda context, arguments: {"bytes": _child_memory(context, **arguments)},
        input_count=lambda arguments: 0,
    ),
}


def _child_memory(context: OperationContext, memory_bytes: int | None) -> int:
    code = "import resource; print(resource.getrlimit(resource.RLIMIT_AS)[0])"
    child = context.run([sys.executable, "-I", "-c", code], memory_bytes=memory_bytes)
    return int(child.stdout_path.read_text())


class _EndlessResponse:
    """A download that keeps sending chunks while the clock moves on."""

    status = 200

    def __init__(self, clock: list[float]) -> None:
        self._clock = clock

    def read(self, size: int) -> bytes:
        self._clock[0] += 61
        return b"\0" * 1024

    def __enter__(self) -> "_EndlessResponse":
        return self

    def __exit__(self, *exc_info: object) -> None:
        return None


def test_a_progressing_download_stops_at_the_deadline(
    storage: FakeStorage, config: DriverConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage.objects["input.bin"] = b"\0" * 1024
    request = {
        "operation": "size",
        "timeout_seconds": 60,
        "inputs": [storage.source("input.bin")],
        "outputs": [],
        "arguments": {},
    }
    clock = [0.0]
    with monkeypatch.context() as patch:
        # The driver and transfers share the time module, so this moves both clocks.
        patch.setattr(transfer.time, "monotonic", lambda: clock[0])
        patch.setattr(transfer, "_open", lambda request, deadline: _EndlessResponse(clock))
        with pytest.raises(OperationError) as error:
            handle_request(request, config=config, operations=OPERATIONS)

    assert error.value.code == "timeout"
    assert handle_request(request, config=config, operations=OPERATIONS)["ok"] is True


def test_an_allowed_prefix_can_end_inside_a_bucket_name_but_not_a_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RENDERER_ALLOWED_URL_PREFIXES", "https://storage.example/praxis-")
    prefixes = DriverConfig.from_environment().allowed_url_prefixes

    transfer.require_allowed_url("https://storage.example/praxis-one/file", prefixes)
    with pytest.raises(transfer.TransferError):
        transfer.require_allowed_url("https://storage.example/other/file", prefixes)

    monkeypatch.setenv("RENDERER_ALLOWED_URL_PREFIXES", "https://storage.example")
    with pytest.raises(SystemExit):
        DriverConfig.from_environment()


def test_requests_need_the_shared_secret_when_one_is_set(config: DriverConfig) -> None:
    secret = "s" * 32
    server = RendererServer(
        ("127.0.0.1", 0),
        config=DriverConfig(**{**config.__dict__, "shared_secret": secret}),
        operations=OPERATIONS,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        refused = [
            _post(server, {"Authorization": value, "Content-Length": "2"}, b"{}")
            for value in ("", "Bearer " + "t" * 32)
        ]
        accepted = _post(
            server, {"Authorization": f"Bearer {secret}", "Content-Length": "2"}, b"{}"
        )
        malformed = _post(server, {"Authorization": f"Bearer {secret}", "Content-Length": "ten"})
    finally:
        server.shutdown()
        server.server_close()

    assert [(status, body["error"]["code"]) for status, body in refused] == [
        (401, "unauthorized"),
        (401, "unauthorized"),
    ]
    # Past authentication, both reach validation; a bad Content-Length gets a structured error.
    for status, body in (accepted, malformed):
        assert (status, body["error"]["code"]) == (400, "invalid_request")


def test_only_a_zero_input_operation_runs_without_inputs(config: DriverConfig) -> None:
    def request(operation: str) -> dict:
        return {
            "operation": operation,
            "timeout_seconds": 10,
            "inputs": [],
            "outputs": [],
            "arguments": {"values": [1, 2]},
        }

    with pytest.raises(OperationError) as error:
        handle_request(request("size"), config=config, operations=OPERATIONS)

    assert error.value.code == "invalid_request"
    assert handle_request(request("total"), config=config, operations=OPERATIONS)["result"] == {
        "total": 3
    }


def test_an_operation_can_take_more_inputs_up_to_its_own_limit(
    storage: FakeStorage, config: DriverConfig
) -> None:
    storage.objects["input.bin"] = b"\0"

    def request(count: int) -> dict:
        return {
            "operation": "count",
            "timeout_seconds": 10,
            "inputs": [storage.source("input.bin")] * count,
            "outputs": [],
            "arguments": {"count": count},
        }

    result = handle_request(request(12), config=config, operations=OPERATIONS)["result"]
    assert result == {"inputs": 12}
    with pytest.raises(OperationError) as error:
        handle_request(request(13), config=config, operations=OPERATIONS)
    assert error.value.code == "invalid_request"


def test_an_output_over_the_callers_limit_is_refused_before_it_is_uploaded(
    storage: FakeStorage, config: DriverConfig
) -> None:
    def request(size: int) -> dict:
        return {
            "operation": "write",
            "timeout_seconds": 10,
            "inputs": [],
            "outputs": [storage.target(f"{size}.bin") | {"max_size_bytes": 100}],
            "arguments": {"size": size},
        }

    handle_request(request(100), config=config, operations=OPERATIONS)
    with pytest.raises(OperationError) as error:
        handle_request(request(101), config=config, operations=OPERATIONS)

    assert error.value.code == "output_too_large"
    assert list(storage.uploads) == ["100.bin"]


def test_a_child_memory_limit_can_only_be_lowered(config: DriverConfig) -> None:
    def limit(memory_bytes: int | None) -> int:
        request = {
            "operation": "child_memory",
            "timeout_seconds": 10,
            "inputs": [],
            "outputs": [],
            "arguments": {"memory_bytes": memory_bytes},
        }
        return handle_request(request, config=config, operations=OPERATIONS)["result"]["bytes"]

    assert limit(None) == config.child_memory_bytes
    assert limit(256 * 1024**2) == 256 * 1024**2
    assert limit(2 * config.child_memory_bytes) == config.child_memory_bytes


def test_a_request_over_the_services_size_cap_is_refused(config: DriverConfig) -> None:
    server = RendererServer(
        ("127.0.0.1", 0), config=config, operations=OPERATIONS, max_request_bytes=1024
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        body = json.dumps(
            {
                "operation": "total",
                "timeout_seconds": 10,
                "inputs": [],
                "outputs": [],
                "arguments": {"values": [1] * 1000},
            }
        ).encode()
        within = _post(server, {"Content-Length": "1024"}, body[:1024])
        over = _post(server, {"Content-Length": str(len(body))}, body)
    finally:
        server.shutdown()
        server.server_close()

    # The truncated body passes the size check and fails as JSON instead.
    assert within[1]["error"]["message"] == "Bad JSON."
    assert over[1]["error"]["message"] == "Bad request size."


def _post(server: RendererServer, headers: dict[str, str], body: bytes = b"") -> tuple[int, dict]:
    connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    connection.putrequest("POST", "/v1/operations")
    for name, value in headers.items():
        connection.putheader(name, value)
    connection.endheaders(body or None)
    response = connection.getresponse()
    return response.status, json.loads(response.read())
