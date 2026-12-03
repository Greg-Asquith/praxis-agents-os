# apps/api/tests/integrations/microsoft_teams/test_microsoft_teams_tools.py

"""Microsoft Teams tool scoping, typed results, and audit evidence."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic_ai import ModelRetry

from integrations.microsoft_teams.entity_resolvers import meeting as meeting_resolver
from integrations.microsoft_teams.references import TeamsMeetingReference
from integrations.microsoft_teams.tools.read_transcript import (
    DEFINITION as READ_TRANSCRIPT,
    microsoft_teams_read_transcript,
)
from services.integrations.context.domain import ResolvedActiveContext
from tests.integrations.microsoft_teams.support import context, entry, graph, transcript


def _reference(account_id="account"):
    return TeamsMeetingReference(account_id=account_id, event_id="event-1", label="Teams meeting")


async def test_transcript_read_is_typed_and_its_audit_holds_only_the_event_id(monkeypatch):
    audit = AsyncMock(return_value=uuid4())
    monkeypatch.setattr(
        "services.integrations.operations.record_integration_operation_audit_event", audit
    )
    async with graph(transcripts=(transcript("this-week", "2026-11-16T09:02:00"),)) as client:
        monkeypatch.setattr(
            "integrations.microsoft_teams.tools.read_transcript.teams_client",
            AsyncMock(return_value=client),
        )
        result = await microsoft_teams_read_transcript(
            context(entry(), tool_name="microsoft_teams_read_transcript"), meeting=_reference()
        )

    READ_TRANSCRIPT.output_model.model_validate(result)
    [account] = result["results"]
    assert "Budget is agreed." in account["data"]["markdown"].content
    recorded = audit.await_args.kwargs
    assert recorded["external_ref"] == "event-1"
    evidence = repr(recorded)
    assert not any(text in evidence for text in ("Budget", "Dana", "Weekly planning"))


async def test_meeting_from_an_unselected_account_fails_before_credentials(monkeypatch):
    factory = AsyncMock()
    monkeypatch.setattr("integrations.microsoft_teams.tools.read_transcript.teams_client", factory)
    with pytest.raises(ModelRetry, match="no longer in the active integration context"):
        await microsoft_teams_read_transcript(
            context(entry(), tool_name="microsoft_teams_read_transcript"),
            meeting=_reference("someone-else"),
        )
    factory.assert_not_awaited()


async def test_meeting_choice_outside_the_selected_accounts_resolves_without_provider_io(
    monkeypatch,
):
    factory = AsyncMock()
    monkeypatch.setattr(meeting_resolver, "teams_client_for_principal", factory)
    ctx = type("Ctx", (), {"active_context": ResolvedActiveContext(entries=(entry(),))})()
    reference = _reference("someone-else")
    assert await meeting_resolver.resolve_meetings(ctx, [reference.model_dump()], {}) == ()
    factory.assert_not_awaited()
