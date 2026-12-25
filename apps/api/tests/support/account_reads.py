# apps/api/tests/support/account_reads.py

"""A stand-in provider and read tool for data a widget reads with no run."""

import asyncio
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

import pytest
from pydantic_ai import RunContext
from sqlalchemy.ext.asyncio import AsyncSession

from models.integrations import IntegrationConnection, IntegrationResource
from models.user import User
from models.workspace import Workspace
from services.agents.runtime.tools.contract import (
    TOOL_POLICY_AUTO,
    IntegrationToolBinding,
    RuntimeToolDefinition,
)
from services.agents.runtime.tools.registry import RUNTIME_TOOL_CATALOG
from services.agents.runtime.untrusted import UntrustedNode
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.context.fan_out import run_context_fan_out
from services.integrations.context.results import serialize_fan_out_results
from services.integrations.credentials.get_usable_connection_credential import (
    get_usable_connection_credential,
)
from services.integrations.manifest import PROVIDER_MANIFESTS, IntegrationProviderManifest
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)
from tests.factories import (
    build_external_credential,
    build_integration_connection,
    build_integration_resource,
)

READ_TOOL = "test_visits_report"
_BINDING = IntegrationToolBinding(
    provider_keys=frozenset({"test_provider"}), resource_types=frozenset({"test_resource"})
)


@dataclass
class FakeProvider:
    """Records each request and returns or raises what the test sets."""

    requests: list[dict[str, Any]] = field(default_factory=list)
    visits: Any = 10
    error: Exception | None = None
    # Set to hold every request until the test lets go.
    gate: asyncio.Event | None = None
    asked: asyncio.Event = field(default_factory=asyncio.Event)

    async def answer(
        self, ctx: RunContext[Any], *, period: str, entry: ResolvedContextEntry
    ) -> dict[str, Any]:
        # Real tools do this before each request, on the session the read gives them.
        await get_usable_connection_credential(
            ctx.deps.db,
            connection_id=entry.connection_id,
            actor=ctx.deps.user,
            workspace=ctx.deps.workspace,
        )
        self.requests.append(
            {
                "period": period,
                "account": entry.external_id,
                "person": ctx.deps.user.id,
                "open_transaction": ctx.deps.db.in_transaction(),
            }
        )
        self.asked.set()
        if self.gate is not None:
            await self.gate.wait()
        if self.error is not None:
            raise self.error
        return {
            "visits": self.visits,
            "page": UntrustedNode(
                source_kind="report", source_ref=entry.external_id, content="<b>Home</b>"
            ),
        }


def install_fake_provider(monkeypatch: pytest.MonkeyPatch) -> FakeProvider:
    provider = FakeProvider()

    async def test_visits_report(ctx: RunContext[Any], period: str) -> dict[str, Any]:
        async def operation(entry):
            async def execute():
                return IntegrationAuditOutcome(
                    await provider.answer(ctx, period=period, entry=entry)
                )

            return await run_audited_integration_operation(
                ctx, entry, tool_name=READ_TOOL, operation="run_report", execute=execute
            )

        results = await run_context_fan_out(ctx, binding=_BINDING, operation=operation)
        return {"results": serialize_fan_out_results(results)}

    monkeypatch.setitem(
        PROVIDER_MANIFESTS,
        "test_provider",
        IntegrationProviderManifest(
            provider_key="test_provider",
            display_name="Test Provider",
            auth_modes=("oauth",),
            owner_scope="either",
            resource_types=("test_resource",),
        ),
    )
    monkeypatch.setitem(
        RUNTIME_TOOL_CATALOG,
        READ_TOOL,
        RuntimeToolDefinition(
            name=READ_TOOL,
            function=test_visits_report,
            description="Count visits.",
            label="Visits Report",
            provider="test_provider",
            default_policy=TOOL_POLICY_AUTO,
            supports_auto=True,
            takes_ctx=True,
            integration_binding=_BINDING,
            readable_without_run=True,
        ),
    )
    return provider


async def add_account(
    db: AsyncSession,
    *,
    user: User,
    workspace: Workspace | None = None,
    external_id: str = "site-1",
) -> tuple[IntegrationConnection, IntegrationResource]:
    """Connects an account for a workspace, or for one person when no workspace is given."""
    credential = build_external_credential(principal_fingerprint=uuid4().hex * 2)
    connection = build_integration_connection(
        credential=credential,
        user=user,
        workspace=workspace,
        owner_user_id=None if workspace is not None else user.id,
        status="active",
    )
    db.add(credential)
    await db.flush()
    db.add(connection)
    await db.flush()
    resource = build_integration_resource(
        connection=connection, external_id=external_id, display_name="Example site", enabled=True
    )
    db.add(resource)
    await db.flush()
    return connection, resource
