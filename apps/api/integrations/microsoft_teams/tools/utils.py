# apps/api/integrations/microsoft_teams/tools/utils.py

"""Microsoft Teams context binding, credentials, and bounded results."""

from pydantic_ai import ModelRetry
from pydantic_core import to_json

from services.agents.runtime.tools.contract import IntegrationToolBinding, ToolFieldPresentation
from services.integrations.context.results import serialize_fan_out_results
from services.integrations.microsoft_graph import (
    MicrosoftGraphClient,
    graph_client_for_principal,
)

from ..references import TeamsMeetingReference
from ..settings import microsoft_teams_settings

TEAMS_ACCOUNT_BINDING = IntegrationToolBinding(
    provider_keys=frozenset({"microsoft_teams"}), resource_types=frozenset({"teams_account"})
)
RESULTS_FIELD = (ToolFieldPresentation(key="results", label="Accounts", format="list"),)
MEETING_FIELD = ToolFieldPresentation(
    key="meeting", label="Meeting", format="entity", entity_kind="teams_meeting"
)
MAX_RESULT_BYTES = 768 * 1024


def bounded_output(results) -> dict:
    output = {"results": serialize_fan_out_results(results)}
    if len(to_json(output)) > MAX_RESULT_BYTES:
        raise ModelRetry("Microsoft Teams returned too much data. Ask for fewer results.")
    return output


async def teams_client(ctx, entry) -> MicrosoftGraphClient:
    return await teams_client_for_principal(
        ctx.deps.db, actor=ctx.deps.user, workspace=ctx.deps.workspace, entry=entry
    )


async def teams_client_for_principal(db, *, actor, workspace, entry) -> MicrosoftGraphClient:
    return graph_client_for_principal(
        db,
        actor=actor,
        workspace=workspace,
        entry=entry,
        provider_key="microsoft_teams",
        reconnect_message="The Microsoft Teams connection needs to be reconnected.",
    )


def microsoft_teams_available() -> bool:
    return bool(microsoft_teams_settings.MICROSOFT_TEAMS_OAUTH_CLIENT_ID.strip())


def meeting_result(entry, meeting: dict) -> dict:
    # A fixed label keeps provider text out of the unframed reference.
    return {key: value for key, value in meeting.items() if key != "event_id"} | {
        "reference": TeamsMeetingReference(
            account_id=entry.external_id,
            event_id=meeting["event_id"],
            start=meeting["start"],
            label="Teams meeting",
        )
    }
