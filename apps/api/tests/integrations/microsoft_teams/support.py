# apps/api/tests/integrations/microsoft_teams/support.py

"""Microsoft Teams Graph transport and run context fixtures."""

from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import httpx2

from services.integrations.context.domain import ResolvedActiveContext, ResolvedContextEntry
from services.integrations.microsoft_graph import MicrosoftGraphClient, fixed_access_token

JOIN_URL = "https://teams.microsoft.com/l/meetup-join/19%3ameeting_abc%40thread.v2/0"
VTT = b"WEBVTT\n\n00:00:01.000 --> 00:00:03.000\n<v Dana Example>Budget is agreed.</v>\n"


def entry(account_id="account"):
    return ResolvedContextEntry(
        integration_resource_id=uuid4(),
        provider_key="microsoft_teams",
        resource_type="teams_account",
        external_id=account_id,
        display_name="dana@example.com",
        connection_id=uuid4(),
        connection_label="Microsoft Teams",
        connection_status="active",
        write_allowed=False,
    )


def context(*entries, tool_name):
    return SimpleNamespace(
        deps=SimpleNamespace(
            active_context=ResolvedActiveContext(entries=entries),
            db=object(),
            user=object(),
            workspace=SimpleNamespace(id=uuid4()),
            agent=SimpleNamespace(id=uuid4(), name="Meetings agent"),
            run=SimpleNamespace(id=uuid4(), user_id=uuid4()),
        ),
        tool_name=tool_name,
        tool_call_id="call-1",
    )


def graph_event(event_id="event-1", **values):
    return {
        "id": event_id,
        "subject": "Weekly planning",
        "start": {"dateTime": "2026-11-16T09:00:00.0000000", "timeZone": "UTC"},
        "end": {"dateTime": "2026-11-16T10:00:00.0000000", "timeZone": "UTC"},
        "onlineMeeting": {"joinUrl": JOIN_URL},
        "type": "occurrence",
        **values,
    }


def transcript(transcript_id, created):
    return {"id": transcript_id, "createdDateTime": f"{created}.1234567Z"}


def report(report_id, started):
    return {"id": report_id, "meetingStartDateTime": f"{started}.945Z"}


def attendee(name, email, seconds, *, role="Attendee", joined=None, left=None, user_id=None):
    return {
        "emailAddress": email,
        "totalAttendanceInSeconds": seconds,
        "role": role,
        "identity": {"id": user_id, "displayName": name},
        "attendanceIntervals": [{"joinDateTime": joined, "leaveDateTime": left}],
    }


def content_response(request, data=VTT):
    return httpx2.Response(200, content=data, headers={"Content-Type": request.headers["Accept"]})


def graph_error(inner_code):
    return httpx2.Response(
        403, json={"error": {"code": "Forbidden", "innerError": {"code": inner_code}}}
    )


@asynccontextmanager
async def graph(
    *,
    transcripts=(),
    content=content_response,
    event=None,
    requests=None,
    reports=(),
    records=None,
):
    """Yields a Graph client whose transport serves one meeting, its transcripts, and its
    attendance reports. `records` maps a report ID to its records, or is one response."""

    def handler(request):
        if requests is not None:
            requests.append(request)
        path = request.url.path
        if path.endswith("/content"):
            return content(request)
        if path.endswith("/transcripts"):
            return httpx2.Response(200, json={"value": list(transcripts)})
        if path.endswith("/attendanceRecords"):
            if isinstance(records, httpx2.Response):
                return records
            return httpx2.Response(200, json={"value": (records or {})[path.split("/")[-2]]})
        if path.endswith("/attendanceReports"):
            return httpx2.Response(200, json={"value": list(reports)})
        if path.endswith("/me/onlineMeetings"):
            return httpx2.Response(200, json={"value": [{"id": "meeting-1"}]})
        return httpx2.Response(200, json=event or graph_event())

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as transport:
        yield MicrosoftGraphClient(
            fixed_access_token("token"), provider_key="microsoft_teams", client=transport
        )
