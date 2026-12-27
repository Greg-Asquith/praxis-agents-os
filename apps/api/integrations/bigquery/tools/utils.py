# apps/api/integrations/bigquery/tools/utils.py

"""Shared BigQuery context, credential, routing, and audit helpers."""

import re
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from typing import Any

from pydantic_ai import ModelRetry, RunContext

from services.agents.runtime.context import RuntimeDeps
from services.agents.runtime.tools.contract import IntegrationToolBinding
from services.integrations.account_reads.domain import AccountReadDeps
from services.integrations.context.domain import ResolvedContextEntry
from services.integrations.credentials import (
    GoogleServiceAccountTokenProvider,
    get_usable_connection_credential,
    parse_google_service_account_json,
)
from services.integrations.operations import (
    IntegrationAuditOutcome,
    run_audited_integration_operation,
)
from services.secrets import resolve_secret
from services.secrets.domain import SecretReference

from ..client import BigQueryClient
from ..discover_resources import BIGQUERY_SCOPE

BIGQUERY_BINDING = IntegrationToolBinding(
    provider_keys=frozenset({"bigquery"}),
    resource_types=frozenset({"bigquery_dataset"}),
)
_LABEL_CHARACTER = re.compile(r"[^a-z0-9_-]+")
_SERVICE_ACCOUNT_PROVIDERS: dict[
    tuple[str, str],
    GoogleServiceAccountTokenProvider,
] = {}


def active_bigquery_entries(ctx: RunContext[RuntimeDeps]) -> tuple[ResolvedContextEntry, ...]:
    active_context = ctx.deps.active_context
    entries = (
        active_context.compatible_entries(BIGQUERY_BINDING) if active_context is not None else ()
    )
    if not entries:
        raise ModelRetry(
            "No BigQuery datasets are in the active context. "
            "Ask the user to select a BigQuery dataset or context group."
        )
    return entries


def dataset_coordinates(entry: ResolvedContextEntry) -> tuple[str, str]:
    project_id = str(entry.permissions_metadata.get("project_id", "")).strip()
    dataset_id = str(entry.permissions_metadata.get("dataset_id", "")).strip()
    if not project_id or not dataset_id:
        raise ModelRetry(
            f"{entry.display_name} is missing BigQuery routing metadata. "
            "Ask the user to refresh the connection's resources."
        )
    return project_id, dataset_id


def dataset_location(entry: ResolvedContextEntry) -> str:
    location = str(entry.permissions_metadata.get("location", "")).strip()
    if not location:
        raise ModelRetry(
            f"{entry.display_name} is missing its BigQuery location. "
            "Ask the user to refresh the connection's resources."
        )
    return location


async def bigquery_query_client(
    ctx: RunContext[RuntimeDeps],
    entry: ResolvedContextEntry,
) -> tuple[BigQueryClient, str]:
    credential = await get_usable_connection_credential(
        ctx.deps.db,
        connection_id=entry.connection_id,
        actor=ctx.deps.user,
        workspace=ctx.deps.workspace,
    )
    if credential.auth_mode != "service_account":
        raise ModelRetry("The BigQuery connection needs to be reconnected.")
    cache_key = (str(credential.id), credential.secret_version or "")
    provider = _SERVICE_ACCOUNT_PROVIDERS.get(cache_key)
    if provider is None:
        raw = await resolve_secret(
            ctx.deps.db,
            SecretReference(
                provider=credential.secret_provider or "",
                name=credential.secret_name or "",
                version=credential.secret_version or "",
            ),
            workspace_id=ctx.deps.workspace.id,
            actor_id=ctx.deps.user.id,
        )
        provider = GoogleServiceAccountTokenProvider(
            parse_google_service_account_json(raw, provider_key="bigquery"),
            provider_key="bigquery",
            scope=BIGQUERY_SCOPE,
        )
        _SERVICE_ACCOUNT_PROVIDERS[cache_key] = provider

    async def access_token(force: bool) -> str:
        await get_usable_connection_credential(
            ctx.deps.db,
            connection_id=entry.connection_id,
            actor=ctx.deps.user,
            workspace=ctx.deps.workspace,
        )
        return await provider.access_token(force)

    return BigQueryClient(access_token), provider.credentials.project_id


async def run_multi_context_query_with_audit(
    ctx: RunContext[RuntimeDeps],
    entries: Sequence[ResolvedContextEntry],
    *,
    tool_name: str,
    operation: str,
    execute: Callable[[], Awaitable[Any]],
) -> Any:
    """Execute one query and project its audit result onto every dataset context."""
    if not entries:
        raise ValueError("BigQuery multi-context audit requires at least one entry")

    outcome: IntegrationAuditOutcome[Any] | None = None

    async def execute_once() -> IntegrationAuditOutcome[Any]:
        nonlocal outcome
        outcome = IntegrationAuditOutcome(await execute())
        return outcome

    try:
        result = await run_audited_integration_operation(
            ctx,
            entries[0],
            tool_name=tool_name,
            operation=operation,
            execute=execute_once,
        )
    except Exception as exc:

        async def raise_same_error(error: Exception = exc) -> IntegrationAuditOutcome[Any]:
            raise error

        for entry in entries[1:]:
            with suppress(Exception):
                await run_audited_integration_operation(
                    ctx,
                    entry,
                    tool_name=tool_name,
                    operation=operation,
                    execute=raise_same_error,
                )
        raise
    if outcome is None:
        raise RuntimeError("BigQuery query completed without an audit outcome")
    shared_outcome = outcome

    async def reuse_outcome() -> IntegrationAuditOutcome[Any]:
        return shared_outcome

    for entry in entries[1:]:
        await run_audited_integration_operation(
            ctx,
            entry,
            tool_name=tool_name,
            operation=operation,
            execute=reuse_outcome,
        )
    return result


def query_labels(ctx: RunContext[RuntimeDeps]) -> dict[str, str]:
    labels = {"praxis_workspace": _label_value(str(ctx.deps.workspace.id))}
    # A read for a Home widget or an Artifact has no run.
    if isinstance(ctx.deps, AccountReadDeps):
        return labels | {"praxis_agent": _label_value(str(ctx.deps.reader.agent_id))}
    return labels | {
        "praxis_agent": _label_value(str(ctx.deps.agent.id)),
        "praxis_run": _label_value(str(ctx.deps.run.id)),
    }


def _label_value(value: str) -> str:
    normalized = _LABEL_CHARACTER.sub("-", value.lower()).strip("-_")
    return normalized[:63] or "unknown"
