# apps/api/tests/services/test_observability.py

from typing import Any

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import ValidationError

from core import observability
from tests.support.settings import production_settings


def test_settings_reject_agent_trace_content_in_production() -> None:
    with pytest.raises(ValidationError, match="AGENT_TRACING_INCLUDE_CONTENT"):
        production_settings(AGENT_TRACING_INCLUDE_CONTENT=True)


def test_settings_reject_metrics_without_token_outside_dev() -> None:
    with pytest.raises(ValidationError, match="METRICS_TOKEN"):
        production_settings(METRICS_ENABLED=True)


def test_setup_agent_tracing_configures_once(monkeypatch: pytest.MonkeyPatch) -> None:
    configure_calls: list[dict[str, Any]] = []
    instrument_calls: list[Any] = []

    monkeypatch.setattr(observability, "_agent_tracing_configured", False)
    monkeypatch.setattr(observability.settings, "AGENT_TRACING_ENABLED", True)
    monkeypatch.setattr(observability.settings, "AGENT_TRACING_INCLUDE_CONTENT", True)
    monkeypatch.setattr(
        observability.logfire,
        "configure",
        lambda **kwargs: configure_calls.append(kwargs),
    )
    monkeypatch.setattr(
        observability.PydanticAgent,
        "instrument_all",
        staticmethod(lambda instrument=True: instrument_calls.append(instrument)),
    )

    observability.setup_agent_tracing()
    observability.setup_agent_tracing()

    assert configure_calls == [{"send_to_logfire": "if-token-present"}]
    assert len(instrument_calls) == 1
    instrumentation_settings = instrument_calls[0]
    assert instrumentation_settings.include_content is True
    assert instrumentation_settings.include_binary_content is False
    assert observability._agent_tracing_configured is True


async def test_agent_tracing_does_not_export_request_urls(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(trace, "get_tracer_provider", lambda: provider)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await client.get("/missing?code=secret")

    assert exporter.get_finished_spans() == ()


def test_settings_require_distinct_production_database_roles() -> None:
    with pytest.raises(ValidationError, match="distinct from DATABASE_URL"):
        production_settings(
            DATABASE_MAINTENANCE_URL=(
                "postgresql+asyncpg://praxis_app:other@db.example.com/maintenance?sslmode=require"
            )
        )


def test_settings_require_praxis_app_runtime_role() -> None:
    with pytest.raises(ValidationError, match="praxis_app role"):
        production_settings(
            DATABASE_URL=(
                "postgresql+asyncpg://owner:postgres@db.example.com/postgres?sslmode=require"
            )
        )
