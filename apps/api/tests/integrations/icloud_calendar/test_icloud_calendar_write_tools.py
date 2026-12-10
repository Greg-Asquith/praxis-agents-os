# apps/api/tests/integrations/icloud_calendar/test_icloud_calendar_write_tools.py

"""iCloud Calendar write consent, conditional requests, occurrences, and organiser rules."""

from dataclasses import replace
from datetime import datetime
from unittest.mock import AsyncMock
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from icalendar import Calendar
from pydantic_ai import ModelRetry

from integrations.icloud_calendar.operations.recurrence import expand
from integrations.icloud_calendar.references import ICloudEventReference
from integrations.icloud_calendar.tools.cancel_event import icloud_calendar_cancel_event
from integrations.icloud_calendar.tools.create_event import (
    DEFINITION as CREATE_EVENT,
    icloud_calendar_create_event,
)
from integrations.icloud_calendar.tools.update_event import icloud_calendar_update_event
from tests.integrations.icloud_calendar.support import (
    BRIEFING,
    HOME_PATH,
    ICLOUD_ADDRESS,
    PRINCIPAL_PATH,
    SERIES_HREF,
    SERIES_UID,
    FakeCalDav,
    context,
    entry,
    ics,
)

LONDON = ZoneInfo("Europe/London")
ARGS = {
    "subject": "Quarterly plan",
    "start": "2026-11-18T09:00:00",
    "end": "2026-11-18T10:00:00",
    "attendees": ["dana@example.com"],
    "description": "Agenda",
}
# As iCloud stores a meeting the account organises: by principal path, not email address.
OWN_MEETING = ics(
    "UID:review\r\nSUMMARY:Review\r\nDTSTART:20270330T090000Z\r\nDTEND:20270330T100000Z\r\n"
    f"ORGANIZER;CN=Owner:{PRINCIPAL_PATH}\r\n"
    f"ATTENDEE;PARTSTAT=ACCEPTED:{PRINCIPAL_PATH}\r\n"
    "ATTENDEE;PARTSTAT=NEEDS-ACTION:mailto:dana@example.com"
)


def _reference(href: str, uid: str, recurrence_id: str | None = None) -> ICloudEventReference:
    return ICloudEventReference(
        calendar_id=HOME_PATH, href=href, uid=uid, recurrence_id=recurrence_id, label="iCloud event"
    )


@pytest.fixture
def server(monkeypatch):
    server = FakeCalDav(
        extra_events=(
            (f"{HOME_PATH}briefing.ics", BRIEFING),
            (f"{HOME_PATH}review.ics", OWN_MEETING),
        )
    )
    server.factory = AsyncMock(side_effect=lambda *_args: server.client())
    server.audit = AsyncMock(return_value=uuid4())
    monkeypatch.setattr(
        "services.integrations.operations.record_integration_operation_audit_event", server.audit
    )
    for name in ("create_event", "update_event", "cancel_event"):
        monkeypatch.setattr(
            f"integrations.icloud_calendar.tools.{name}.calendar_client", server.factory
        )
    return server


def _approve(monkeypatch, ctx, args):
    """Records the display the approver saw, as the approval runtime does."""
    display = CREATE_EVENT.approval_display_args(ctx.deps, args)
    monkeypatch.setattr(
        "integrations.icloud_calendar.tools.writes.approved_display_args", lambda _ctx: display
    )
    return display


def _sent(request) -> Calendar:
    return Calendar.from_ical(request.content.decode())


async def test_create_without_approved_details_performs_no_provider_io(server):
    ctx = context(entry(writable=True), tool_name="icloud_calendar_create_event")
    ctx.tool_call_approved = False

    with pytest.raises(ModelRetry, match="approved details are unavailable"):
        await icloud_calendar_create_event(ctx, **ARGS)

    server.factory.assert_not_awaited()
    server.audit.assert_not_awaited()


async def test_create_puts_a_new_event_that_icloud_sends_as_an_invitation(server, monkeypatch):
    ctx = context(entry(writable=True), tool_name="icloud_calendar_create_event")
    assert _approve(monkeypatch, ctx, ARGS)["time_zone"] == "Europe/London"

    result = await icloud_calendar_create_event(ctx, **ARGS)

    [request] = server.writes()
    assert request.method == "PUT"
    assert request.headers["If-None-Match"] == "*"
    [event] = _sent(request).walk("VEVENT")
    assert request.url.path == f"{HOME_PATH}{event['UID']}.ics"
    assert str(event["ORGANIZER"]) == f"mailto:{ICLOUD_ADDRESS}"
    assert str(event["ATTENDEE"]) == "mailto:dana@example.com"
    # Without EMAIL, iCloud failed to invite an attendee outside Apple (live check).
    assert event["ATTENDEE"].params["EMAIL"] == "dana@example.com"
    assert event["DTSTART"].dt == datetime(2026, 11, 18, 9, tzinfo=LONDON)
    pending = server.audit.await_args_list[0].kwargs["operation_detail"].model_dump_json()
    assert all(value not in pending for value in ("Quarterly plan", "Agenda", "dana@example.com"))
    data = result["results"][0]["data"]
    assert (data["outcome"], data["event"].uid) == ("applied", str(event["UID"]))
    CREATE_EVENT.output_model.model_validate(result)


async def test_a_rerun_of_one_approved_create_finds_its_own_event_instead_of_a_duplicate(
    server, monkeypatch
):
    ctx = context(entry(writable=True), tool_name="icloud_calendar_create_event")
    _approve(monkeypatch, ctx, ARGS)
    await icloud_calendar_create_event(ctx, **ARGS)
    # The first attempt stored the event, so the same UID now exists.
    server.write_status = 412

    result = await icloud_calendar_create_event(ctx, **ARGS)

    first, again = server.writes()
    assert first.url == again.url
    assert result["results"][0]["data"]["outcome"] == "applied"


async def test_a_lost_reply_records_unverified_and_is_not_retried(server, monkeypatch):
    server.write_status = 503
    ctx = context(entry(writable=True), tool_name="icloud_calendar_create_event")
    _approve(monkeypatch, ctx, ARGS)

    result = await icloud_calendar_create_event(ctx, **ARGS)

    assert len(server.writes()) == 1
    assert result["results"][0]["data"]["outcome"] == "unverified"
    assert str(server.audit.await_args.kwargs["status"]) == "unverified"


async def test_moving_one_occurrence_writes_a_moved_copy_against_the_read_etag(server):
    reference = _reference(SERIES_HREF, SERIES_UID, "20270329T124500Z")

    result = await icloud_calendar_update_event(
        context(entry(writable=True), tool_name="icloud_calendar_update_event"),
        event=reference,
        start="2027-03-29T15:00:00",
        end="2027-03-29T16:00:00",
        time_zone="Europe/London",
    )

    [request] = server.writes()
    # The ETag the recorded iCloud response gave for the series.
    assert (request.method, request.headers["If-Match"]) == ("PUT", '"etag-1"')
    occurrences = expand(
        _sent(request),
        datetime(2027, 3, 22, tzinfo=LONDON),
        datetime(2027, 4, 6, tzinfo=LONDON),
        LONDON,
    )
    # The rest of the series keeps 13:45; the moved one appears once, at its new time.
    assert [item.start.strftime("%d %H:%M") for item in occurrences] == [
        "22 13:45",
        "29 15:00",
        "05 13:45",
    ]
    assert result["results"][0]["data"]["outcome"] == "applied"


async def test_an_event_changed_since_it_was_read_is_not_overwritten(server):
    server.write_status = 412

    result = await icloud_calendar_update_event(
        context(entry(writable=True), tool_name="icloud_calendar_update_event"),
        event=_reference(f"{HOME_PATH}review.ics", "review"),
        subject="Renamed",
    )

    data = result["results"][0]["data"]
    assert (data["outcome"], data["error_code"]) == ("failed", "event_changed")


async def test_cancelling_one_occurrence_removes_only_that_occurrence(server):
    result = await icloud_calendar_cancel_event(
        context(entry(writable=True), tool_name="icloud_calendar_cancel_event"),
        event=_reference(SERIES_HREF, SERIES_UID, "20270329T124500Z"),
    )

    [request] = server.writes()
    starts = [
        item.start.day
        for item in expand(
            _sent(request),
            datetime(2027, 3, 22, tzinfo=LONDON),
            datetime(2027, 4, 6, tzinfo=LONDON),
            LONDON,
        )
    ]
    assert (request.method, starts) == ("PUT", [22, 5])
    assert result["results"][0]["data"]["outcome"] == "applied"


async def test_a_reference_to_a_whole_series_is_refused_before_any_write(server):
    result = await icloud_calendar_cancel_event(
        context(entry(writable=True), tool_name="icloud_calendar_cancel_event"),
        event=_reference(SERIES_HREF, SERIES_UID),
    )

    assert server.writes() == []
    assert result["results"][0]["error_code"] == "occurrence_required"


async def test_cancelling_your_own_meeting_deletes_it_so_icloud_tells_attendees(server):
    result = await icloud_calendar_cancel_event(
        context(entry(writable=True), tool_name="icloud_calendar_cancel_event"),
        event=_reference(f"{HOME_PATH}review.ics", "review"),
    )

    [request] = server.writes()
    assert (request.method, request.headers["If-Match"]) == ("DELETE", '"etag"')
    assert result["results"][0]["data"]["action"] == "cancelled"


async def test_someone_elses_meeting_is_refused_before_any_write(server):
    result = await icloud_calendar_cancel_event(
        context(entry(writable=True), tool_name="icloud_calendar_cancel_event"),
        event=_reference(f"{HOME_PATH}briefing.ics", "briefing"),
    )

    assert server.writes() == []
    assert result["results"][0]["error_code"] == "not_organizer"


async def test_a_calendar_you_can_only_view_is_refused_before_any_request(server):
    with pytest.raises(ModelRetry, match="only view this iCloud calendar"):
        await icloud_calendar_cancel_event(
            context(entry(writable=False), tool_name="icloud_calendar_cancel_event"),
            event=_reference(f"{HOME_PATH}review.ics", "review"),
        )

    server.factory.assert_not_awaited()


async def test_inviting_the_account_itself_is_asked_again_before_approval():
    ctx = context(entry(writable=True), tool_name="icloud_calendar_create_event")

    # The account organises the event, so iCloud would invite no one.
    with pytest.raises(ModelRetry, match="own address"):
        CREATE_EVENT.args_validator(ctx, **{**ARGS, "attendees": [ICLOUD_ADDRESS.upper()]})


async def test_create_with_two_writable_calendars_asks_which_before_approval():
    work = replace(entry("/1234567890/calendars/work/", writable=True), display_name="Work")
    ctx = context(entry(writable=True), work, tool_name="icloud_calendar_create_event")

    with pytest.raises(ModelRetry, match="Selected calendars: Home, Work"):
        CREATE_EVENT.args_validator(ctx, **ARGS)
