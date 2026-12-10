# apps/api/tests/integrations/icloud_calendar/test_icloud_calendar_provider.py

"""iCloud Calendar discovery, recurrence, time zones, scope checks, and reconnect rules."""

from datetime import datetime
from unittest.mock import AsyncMock
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from pydantic_ai import ModelRetry

from core.exceptions.integration import IntegrationNotFoundError, IntegrationValidationError
from core.settings import settings
from integrations.icloud_calendar.discover_resources import find_calendars
from integrations.icloud_calendar.operations import recurrence
from integrations.icloud_calendar.operations.events import list_events, read_event
from integrations.icloud_calendar.references import ICloudEventReference
from integrations.icloud_calendar.tools.list_events import (
    DEFINITION as LIST_EVENTS,
    icloud_calendar_list_events,
)
from integrations.icloud_calendar.tools.read_event import icloud_calendar_read_event
from integrations.icloud_calendar.tools.utils import client_for_connection
from models.integrations import IntegrationConnection
from models.workspace import WorkspaceRole
from services.agents.runtime.untrusted import UntrustedNode
from services.integrations.connections import connect_api_key
from services.integrations.connections.schemas import ApiKeyConnectRequest
from services.secrets import factory as secrets_factory
from tests.integrations.icloud_calendar.support import (
    ACCOUNT,
    ALL_DAY,
    BRIEFING,
    HOME_PATH,
    ICLOUD_ADDRESS,
    INJECTED,
    SERIES_HREF,
    SERIES_UID,
    WORK_PATH,
    FakeCalDav,
    context,
    entry,
    ics,
)
from tests.routes.integrations.conftest import create_identity

LONDON = ZoneInfo("Europe/London")
HOME_URL = f"https://p42-caldav.icloud.com{HOME_PATH}"
EXTRA_EVENTS = (
    (f"{HOME_PATH}holiday.ics", ALL_DAY),
    (f"{HOME_PATH}briefing.ics", BRIEFING),
)


@pytest.fixture(autouse=True)
def audit(monkeypatch):
    monkeypatch.setattr(
        "services.integrations.operations.record_integration_operation_audit_event",
        AsyncMock(return_value=uuid4()),
    )


async def _list(server: FakeCalDav, start: datetime, end: datetime, zone: ZoneInfo, **kwargs):
    return await list_events(
        server.client(),
        collection_url=HOME_URL,
        start=start,
        end=end,
        zone=zone,
        query=None,
        limit=100,
        hide_private=kwargs.get("hide_private", False),
    )


async def test_the_week_of_the_clock_change_keeps_london_time_and_applies_overrides() -> None:
    events = await _list(
        FakeCalDav(extra_events=EXTRA_EVENTS),
        datetime(2027, 3, 22, tzinfo=LONDON),
        datetime(2027, 4, 26, tzinfo=LONDON),
        LONDON,
    )

    weekly = [event["start"] for event in events if event["uid"] == SERIES_UID]
    # The 12 April meeting moved to 13 April at 13:40; the 19 April one was cancelled.
    assert weekly == [
        "2027-03-22T13:45:00+00:00",
        "2027-03-29T13:45:00+01:00",
        "2027-04-05T13:45:00+01:00",
        "2027-04-13T13:40:00+01:00",
    ]
    [holiday] = [event for event in events if event["uid"] == "holiday"]
    assert (holiday["start"], holiday["end"], holiday["is_all_day"]) == (
        "2027-03-29",
        "2027-03-30",
        True,
    )


async def test_an_all_day_event_keeps_its_date_when_listed_from_los_angeles() -> None:
    los_angeles = ZoneInfo("America/Los_Angeles")

    events = await _list(
        FakeCalDav(extra_events=EXTRA_EVENTS),
        datetime(2027, 3, 29, tzinfo=los_angeles),
        datetime(2027, 3, 30, tzinfo=los_angeles),
        los_angeles,
    )

    assert [(event["uid"], event["start"]) for event in events] == [
        ("holiday", "2027-03-29"),
        (SERIES_UID, "2027-03-29T05:45:00-07:00"),
    ]
    assert events[1]["event_time_zone"] == "Europe/London"


async def test_a_moved_occurrence_reads_at_its_new_time_with_its_series_rule() -> None:
    event = await read_event(
        FakeCalDav().client(),
        collection_url=HOME_URL,
        href=SERIES_HREF,
        uid=SERIES_UID,
        recurrence_id="20270412T124500Z",
        zone=LONDON,
        hide_private=False,
    )

    assert event["start"] == "2027-04-13T13:40:00+01:00"
    assert event["recurrence_summary"] == "Every week, 20 times"


async def test_a_hostile_repeat_rule_is_cut_off_or_skipped(monkeypatch) -> None:
    # An invitation can carry a rule built to generate starts without end.
    monkeypatch.setattr(recurrence, "MAX_GENERATED_STARTS", 100)
    daily = ics("UID:flood\r\nSUMMARY:Flood\r\nDTSTART:20260101T090000Z\r\nRRULE:FREQ=DAILY")
    hourly = ics("UID:hourly\r\nSUMMARY:Hourly\r\nDTSTART:20270322T090000Z\r\nRRULE:FREQ=HOURLY")

    events = await _list(
        FakeCalDav(
            extra_events=((f"{HOME_PATH}flood.ics", daily), (f"{HOME_PATH}hourly.ics", hourly))
        ),
        datetime(2027, 3, 22, tzinfo=LONDON),
        datetime(2027, 3, 23, tzinfo=LONDON),
        LONDON,
    )

    assert [event["uid"] for event in events] == [SERIES_UID]


async def test_event_text_stays_framed_and_private_events_on_shared_calendars_are_masked():
    server = FakeCalDav(extra_events=EXTRA_EVENTS)
    href = f"{HOME_PATH}briefing.ics"
    arguments = {"collection_url": HOME_URL, "href": href, "uid": "briefing"}

    own = await read_event(
        server.client(), **arguments, recurrence_id=None, zone=LONDON, hide_private=False
    )
    shared = await read_event(
        server.client(), **arguments, recurrence_id=None, zone=LONDON, hide_private=True
    )

    assert isinstance(own["body"], UntrustedNode)
    assert (own["body"].content, own["body"].source_kind) == (INJECTED, "icloud_event")
    assert own["attendees"][0]["status"] == "accepted"
    assert (own["attendees"][0]["invitation"], own["attendees"][0]["invitation_code"]) == (
        "failed",
        "5.1",
    )
    assert shared["subject"] == "Private appointment"
    assert shared["body"].content == "" and shared["attendees"] == []
    assert shared["organizer"] is None and shared["attendee_count"] == 0


async def test_discovery_keeps_event_calendars_on_the_partition_host() -> None:
    calendars = await find_calendars(FakeCalDav().client())

    assert [(item.display_name, item.external_id) for item in calendars] == [
        ("Home", HOME_PATH),
        ("Work", WORK_PATH),
    ]
    metadata = calendars[0].permissions_metadata
    assert metadata["collection_url"] == f"https://p42-caldav.icloud.com:443{HOME_PATH}"
    # Apple's preferred address organises new meetings; the urn:uuid entry isn't an address.
    assert metadata["user_addresses"] == [ICLOUD_ADDRESS, ACCOUNT]
    # The principal path is how iCloud names the organiser of a saved event.
    assert "/aMTIzNDU2Nzg5MDEyMzQ1Njc4OTA/principal/" in metadata["user_identities"]
    assert calendars[0].writable


async def test_discovery_refuses_a_calendar_home_outside_icloud() -> None:
    server = FakeCalDav()
    server.home_href = "https://caldav.attacker.example/1234567890/calendars/"

    with pytest.raises(IntegrationValidationError) as exc_info:
        await find_calendars(server.client())

    assert exc_info.value.error_code == "untrusted_host"
    assert {request.url.host for request in server.requests} == {"caldav.icloud.com"}


@pytest.mark.parametrize(
    ("calendar_id", "href"),
    [
        (WORK_PATH, f"{WORK_PATH}event.ics"),
        (HOME_PATH, f"{HOME_PATH}../7F93C100-55A4-41B3-8140-33AD9374E05A/event.ics"),
    ],
    ids=["unselected-calendar", "href-outside-calendar"],
)
async def test_an_event_outside_the_selected_calendars_fails_before_any_request(
    monkeypatch, calendar_id, href
):
    factory = AsyncMock()
    monkeypatch.setattr("integrations.icloud_calendar.tools.read_event.calendar_client", factory)
    reference = ICloudEventReference(
        calendar_id=calendar_id, href=href, uid="event", label="iCloud event"
    )

    with pytest.raises(ModelRetry, match="isn't in your selected iCloud calendars"):
        await icloud_calendar_read_event(
            context(entry(), tool_name="icloud_calendar_read_event"), event=reference
        )

    factory.assert_not_awaited()


async def test_a_refused_password_is_a_reconnect_entry_not_an_empty_day(monkeypatch) -> None:
    server = FakeCalDav()
    server.password = "a-revoked-password"
    client = server.client()
    on_rejected = AsyncMock()
    client._on_rejected = on_rejected
    monkeypatch.setattr(
        "integrations.icloud_calendar.tools.list_events.calendar_client",
        AsyncMock(return_value=client),
    )

    result = await icloud_calendar_list_events(
        context(entry(), tool_name="icloud_calendar_list_events")
    )

    LIST_EVENTS.output_model.model_validate(result)
    [calendar] = result["results"]
    assert (calendar["status"], calendar["error_code"], calendar["data"]) == (
        "error",
        "reconnect_required",
        None,
    )
    on_rejected.assert_awaited_once()


async def test_an_admin_cannot_use_a_members_calendar_connection(
    db_session, monkeypatch, tmp_path
) -> None:
    monkeypatch.setattr(settings, "LOCAL_SECRET_STORE_PATH", str(tmp_path / "secrets.enc.json"))
    monkeypatch.setattr(secrets_factory, "_provider", None)
    monkeypatch.setattr(secrets_factory, "_provider_key", None)
    member, workspace, membership, _headers = await create_identity(
        db_session, role=WorkspaceRole.MEMBER
    )
    admin, _workspace, _membership, _headers = await create_identity(
        db_session, role=WorkspaceRole.ADMIN, workspace=workspace
    )
    connection = await connect_api_key(
        db_session,
        actor=member,
        workspace=workspace,
        membership=membership,
        payload=ApiKeyConnectRequest(
            provider_key="icloud_calendar",
            label="iCloud Calendar",
            account=ACCOUNT,
            api_key="abcd-efgh-ijkl-mnop",
        ),
    )

    row = await db_session.get(IntegrationConnection, connection.id)
    row.status = "active"
    await db_session.flush()

    await client_for_connection(db_session, connection_id=row.id, actor=member, workspace=workspace)
    with pytest.raises(IntegrationNotFoundError):
        await client_for_connection(
            db_session, connection_id=row.id, actor=admin, workspace=workspace
        )
