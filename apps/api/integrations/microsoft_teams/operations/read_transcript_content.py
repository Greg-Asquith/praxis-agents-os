# apps/api/integrations/microsoft_teams/operations/read_transcript_content.py

"""Reads the whole transcript of one meeting occurrence as speaker turns."""

import asyncio
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import quote

from core.exceptions.integration import (
    IntegrationDownloadTooLargeError,
    IntegrationPermissionError,
)
from services.integrations.microsoft_graph import MicrosoftGraphClient

from .list_transcripts import list_transcripts
from .resolve_online_meeting import resolve_online_meeting
from .utils import NO_TRANSCRIPT_DETAIL, meeting_path, teams_error, untrusted
from .vtt import TranscriptLine, parse_transcript

MAX_TRANSCRIPT_BYTES = 5 * 1024 * 1024
_ATTRIBUTED = "text/vtt"
_UNATTRIBUTED = "application/vnd.microsoft.graph.transcript+text"
_OPERATION = "read_transcript_content"


@dataclass(frozen=True)
class MeetingTranscript:
    """Every transcribed session of one occurrence, joined in the order they started."""

    subject: str
    start: datetime
    end: datetime
    sessions: tuple[datetime, ...]
    speaker_names: bool
    lines: tuple[TranscriptLine, ...]

    @property
    def markdown(self) -> str:
        return "\n".join(line.text for line in self.lines)

    def metadata(self, *, event_id: str) -> dict:
        """Returns the result fields a transcript read and a transcript search share."""
        found = bool(self.sessions)
        return {
            "subject": untrusted("teams_meeting", event_id, self.subject),
            "start": f"{self.start:%Y-%m-%dT%H:%M:%S}Z",
            "end": f"{self.end:%Y-%m-%dT%H:%M:%S}Z",
            "sessions": [f"{started:%Y-%m-%dT%H:%M:%S}Z" for started in self.sessions],
            "speaker_names": self.speaker_names,
            "outcome": "transcript" if found else "no_transcript",
            "detail": None if found else NO_TRANSCRIPT_DETAIL,
        }


async def read_transcript_content(
    client: MicrosoftGraphClient, *, event_id: str
) -> MeetingTranscript:
    """Downloads and parses each session's transcript, without speaker names if the tenant
    withholds them.

    Raises:
        IntegrationValidationError: If a transcript is over 5 MiB or is not WebVTT.
    """
    meeting = await resolve_online_meeting(client, event_id=event_id)
    sessions = await list_transcripts(client, meeting=meeting)
    attributed = True
    lines: list[TranscriptLine] = []
    for session in sessions:
        path = (
            f"{meeting_path(meeting.meeting_id)}/transcripts/"
            f"{quote(session.transcript_id, safe='')}/content"
        )
        try:
            data = await _download(client, path, attributed=attributed)
        except IntegrationPermissionError as exc:
            if not attributed or exc.error_code != "speaker_names_disabled":
                raise
            attributed = False
            data = await _download(client, path, attributed=False)
        try:
            turns = await asyncio.to_thread(parse_transcript, data)
        except ValueError:
            raise teams_error(
                "Teams returned a transcript in a format that can't be read.",
                "invalid_transcript",
                operation=_OPERATION,
            ) from None
        lines.append(TranscriptLine(f"## Session started {session.started_at:%Y-%m-%d %H:%M} UTC"))
        lines.extend(turns)
    return MeetingTranscript(
        subject=meeting.subject,
        start=meeting.start,
        end=meeting.end,
        sessions=tuple(session.started_at for session in sessions),
        speaker_names=attributed and bool(sessions),
        lines=tuple(lines),
    )


async def _download(client: MicrosoftGraphClient, path: str, *, attributed: bool) -> bytes:
    try:
        return await client.get_graph_bytes(
            path,
            operation=_OPERATION,
            max_bytes=MAX_TRANSCRIPT_BYTES,
            accept=_ATTRIBUTED if attributed else _UNATTRIBUTED,
        )
    except IntegrationDownloadTooLargeError:
        raise teams_error(
            "This transcript is too large to read.", "transcript_too_large", operation=_OPERATION
        ) from None
