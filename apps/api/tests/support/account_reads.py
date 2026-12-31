# apps/api/tests/support/account_reads.py

"""Stand-in tools for what a widget or an Artifact reads, and for a change an Artifact asks for."""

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
    TOOL_EFFECT_WRITE,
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
        ),
    )
    return provider


RUN_READ_TOOL = "test_notes_search"


@dataclass
class FakeNotes:
    """Records each search a run makes and returns what the test sets."""

    searches: list[dict[str, Any]] = field(default_factory=list)
    notes: Any = "Renewal is due in May."
    # Set to hold every search until the test lets go.
    gate: asyncio.Event | None = None
    # Released once by each search as it starts.
    started: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(0))


def install_run_read_tool(monkeypatch: pytest.MonkeyPatch) -> FakeNotes:
    """Adds a read with no connected account, which a source reads through an Artifact run."""
    notes = FakeNotes()

    async def test_notes_search(ctx: RunContext[Any], query: str) -> dict[str, Any]:
        notes.searches.append({"query": query, "person": ctx.deps.user.id, "run": ctx.deps.run.id})
        notes.started.release()
        if notes.gate is not None:
            await notes.gate.wait()
        found = UntrustedNode(source_kind="note", source_ref="note-1", content=notes.notes)
        return {"query": query, "notes": [found]}

    monkeypatch.setitem(
        RUNTIME_TOOL_CATALOG,
        RUN_READ_TOOL,
        RuntimeToolDefinition(
            name=RUN_READ_TOOL,
            function=test_notes_search,
            description="Search notes.",
            label="Notes Search",
            default_policy=TOOL_POLICY_AUTO,
            supports_auto=True,
            takes_ctx=True,
            run_read="standard",
        ),
    )
    return notes


CHANGE_TOOL = "test_add_note"


@dataclass
class FakeChanges:
    """Records each change a run makes."""

    made: list[dict[str, Any]] = field(default_factory=list)
    error: Exception | None = None


def install_change_tool(monkeypatch: pytest.MonkeyPatch) -> FakeChanges:
    """Adds a change with no connected account, which an Artifact can declare as an action."""
    changes = FakeChanges()

    async def test_add_note(ctx: RunContext[Any], folder: str, text: str) -> dict[str, Any]:
        if changes.error is not None:
            raise changes.error
        changes.made.append({"folder": folder, "text": text, "person": ctx.deps.user.id})
        return {"saved": True, "secret": "only the person sees this"}

    monkeypatch.setitem(
        RUNTIME_TOOL_CATALOG,
        CHANGE_TOOL,
        RuntimeToolDefinition(
            name=CHANGE_TOOL,
            function=test_add_note,
            description="Add a note.",
            label="Add Note",
            effect=TOOL_EFFECT_WRITE,
            # Automatic for an agent, so the test shows an Artifact's change still waits.
            default_policy=TOOL_POLICY_AUTO,
            supports_auto=True,
            takes_ctx=True,
        ),
    )
    return changes


ACCOUNT_CHANGE_TOOL = "test_add_page"


def install_account_change_tool(monkeypatch: pytest.MonkeyPatch) -> FakeChanges:
    """Adds a change to a connected account. Call install_fake_provider first."""
    changes = FakeChanges()
    binding = IntegrationToolBinding(
        provider_keys=_BINDING.provider_keys,
        resource_types=_BINDING.resource_types,
        requires_write=True,
    )

    async def test_add_page(ctx: RunContext[Any], title: str) -> dict[str, Any]:
        async def operation(entry: ResolvedContextEntry) -> dict[str, Any]:
            if changes.error is not None:
                raise changes.error
            changes.made.append({"title": title, "account": entry.external_id})
            return {"saved": True}

        results = await run_context_fan_out(ctx, binding=binding, operation=operation)
        return {"results": serialize_fan_out_results(results)}

    monkeypatch.setitem(
        RUNTIME_TOOL_CATALOG,
        ACCOUNT_CHANGE_TOOL,
        RuntimeToolDefinition(
            name=ACCOUNT_CHANGE_TOOL,
            function=test_add_page,
            description="Add a page.",
            label="Add Page",
            provider="test_provider",
            effect=TOOL_EFFECT_WRITE,
            takes_ctx=True,
            integration_binding=binding,
        ),
    )
    return changes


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
