# apps/api/integrations/microsoft_teams/operations/attendance.py

"""Reads who attended one occurrence of a Teams meeting and for how long."""

from datetime import datetime
from typing import Any
from urllib.parse import quote

from core.exceptions.integration import IntegrationNotFoundError, IntegrationPermissionError
from services.integrations.microsoft_graph import MicrosoftGraphClient

from .resolve_online_meeting import MAX_SESSIONS, OnlineMeeting, resolve_online_meeting
from .utils import instant_text, meeting_path, teams_error, text, untrusted, utc_instant

MAX_PARTICIPANTS = 500
NO_ATTENDANCE_DETAIL = (
    "No attendance report was found for this meeting. Teams makes one after the meeting ends, "
    "only when attendance reports are turned on for the meeting, and keeps it for one year."
)
_OPERATION = "read_attendance"
_ROLES = ("unknown", "attendee", "presenter", "organizer")


async def read_attendance(client: MicrosoftGraphClient, *, event_id: str) -> dict:
    """Returns the occurrence's participants, longest attendance first.

    A meeting that was left and started again has one report per session, so a person's
    sessions are added together.

    Raises:
        IntegrationValidationError: If Teams refuses this account the meeting's reports.
    """
    meeting = await resolve_online_meeting(client, event_id=event_id)
    try:
        sessions = await _sessions(client, meeting)
        people: dict[str, dict[str, Any]] = {}
        for report_id, _started_at in sessions:
            records = await client.paginate(
                f"{meeting_path(meeting.meeting_id)}/attendanceReports/"
                f"{quote(report_id, safe='')}/attendanceRecords",
                operation=_OPERATION,
                params=None,
                max_items=MAX_PARTICIPANTS + 1,
                max_pages=10,
            )
            for index, record in enumerate(records):
                _add(people, record, fallback_key=f"{report_id}:{index}")
    except (IntegrationNotFoundError, IntegrationPermissionError) as exc:
        if exc.error_code:
            raise
        raise teams_error(
            "Teams didn't share this meeting's attendance with this account. Usually only the "
            "organiser or a co-organiser can read it.",
            "attendance_unavailable",
            operation=_OPERATION,
        ) from None
    ranked = sorted(people.values(), key=lambda person: person["total_seconds"], reverse=True)
    participants = [_participant(person, event_id) for person in ranked[:MAX_PARTICIPANTS]]
    return {
        "subject": untrusted("teams_meeting", event_id, meeting.subject),
        "start": instant_text(meeting.start),
        "end": instant_text(meeting.end),
        "sessions": [instant_text(started_at) for _report_id, started_at in sessions],
        "outcome": "attendance" if sessions else "no_attendance",
        "detail": None if sessions else NO_ATTENDANCE_DETAIL,
        "participants": participants,
        "count": len(participants),
        "has_more": len(ranked) > MAX_PARTICIPANTS,
    }


async def _sessions(
    client: MicrosoftGraphClient, meeting: OnlineMeeting
) -> list[tuple[str, datetime]]:
    # Graph returns the 50 most recent reports of a meeting, across every occurrence.
    reports = await client.paginate(
        f"{meeting_path(meeting.meeting_id)}/attendanceReports",
        operation=_OPERATION,
        params=None,
        max_items=50,
        max_pages=2,
    )
    sessions = []
    for report in reports:
        report_id = report.get("id")
        started_at = utc_instant(report.get("meetingStartDateTime"))
        if (
            isinstance(report_id, str)
            and 1 <= len(report_id) <= 1_000
            and started_at is not None
            and meeting.held(started_at)
        ):
            sessions.append((report_id, started_at))
    return sorted(sessions, key=lambda session: session[1])[:MAX_SESSIONS]


def _add(people: dict[str, dict[str, Any]], record: dict[str, Any], *, fallback_key: str) -> None:
    identity = record.get("identity")
    identity = identity if isinstance(identity, dict) else {}
    email = text(record.get("emailAddress"), 320)
    # Guests can lack a directory ID and an address, and then each record is its own person.
    key = text(identity.get("id"), 200) or email.casefold() or fallback_key
    person = people.setdefault(
        key,
        {"name": "", "email": "", "role": 0, "total_seconds": 0, "joins": [], "leaves": []},
    )
    person["name"] = person["name"] or text(identity.get("displayName"), 200)
    person["email"] = person["email"] or email
    role = str(record.get("role")).lower()
    person["role"] = max(person["role"], _ROLES.index(role) if role in _ROLES else 0)
    seconds = record.get("totalAttendanceInSeconds")
    if isinstance(seconds, int) and not isinstance(seconds, bool) and seconds > 0:
        person["total_seconds"] += seconds
    intervals = record.get("attendanceIntervals")
    for interval in intervals if isinstance(intervals, list) else []:
        if not isinstance(interval, dict):
            continue
        # Graph sends null for a join or leave time it didn't record.
        for field, times in (("joinDateTime", "joins"), ("leaveDateTime", "leaves")):
            moment = utc_instant(interval.get(field))
            if moment is not None:
                person[times].append(moment)


def _participant(person: dict[str, Any], event_id: str) -> dict[str, Any]:
    return {
        "name": untrusted("teams_attendance", event_id, person["name"]),
        "email": untrusted("teams_attendance", event_id, person["email"]),
        "role": _ROLES[person["role"]],
        "total_seconds": person["total_seconds"],
        "first_join": instant_text(min(person["joins"])) if person["joins"] else None,
        "last_leave": instant_text(max(person["leaves"])) if person["leaves"] else None,
    }
