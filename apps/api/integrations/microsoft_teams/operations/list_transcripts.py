# apps/api/integrations/microsoft_teams/operations/list_transcripts.py

"""Lists the transcripts that belong to one occurrence of a Teams meeting."""

from dataclasses import dataclass
from datetime import datetime

from services.integrations.microsoft_graph import MicrosoftGraphClient

from .resolve_online_meeting import MAX_SESSIONS, OnlineMeeting
from .utils import meeting_path, utc_instant


@dataclass(frozen=True)
class TranscriptSession:
    transcript_id: str
    started_at: datetime


async def list_transcripts(
    client: MicrosoftGraphClient, *, meeting: OnlineMeeting
) -> list[TranscriptSession]:
    """Returns the occurrence's transcribed sessions in the order they started."""
    transcripts = await client.paginate(
        f"{meeting_path(meeting.meeting_id)}/transcripts",
        operation="list_transcripts",
        params=None,
        max_items=1_000,
        max_pages=10,
    )
    sessions = []
    for transcript in transcripts:
        transcript_id = transcript.get("id")
        started_at = utc_instant(transcript.get("createdDateTime"))
        if (
            isinstance(transcript_id, str)
            and 1 <= len(transcript_id) <= 1_000
            and started_at is not None
            and meeting.held(started_at)
        ):
            sessions.append(TranscriptSession(transcript_id, started_at))
    return sorted(sessions, key=lambda session: session.started_at)[:MAX_SESSIONS]
