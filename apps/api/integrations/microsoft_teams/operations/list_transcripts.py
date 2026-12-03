# apps/api/integrations/microsoft_teams/operations/list_transcripts.py

"""Lists the transcripts that belong to one occurrence of a Teams meeting."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from services.integrations.microsoft_graph import MicrosoftGraphClient

from .resolve_online_meeting import OnlineMeeting
from .utils import meeting_path

# A recurring meeting keeps one meeting ID, so start times pick the occurrence's sessions.
EARLY_START = timedelta(minutes=60)
LATE_START = timedelta(minutes=180)
MAX_SESSIONS = 5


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
        started_at = _utc(transcript.get("createdDateTime"))
        if (
            isinstance(transcript_id, str)
            and 1 <= len(transcript_id) <= 1_000
            and started_at is not None
            and meeting.start - EARLY_START <= started_at <= meeting.end + LATE_START
        ):
            sessions.append(TranscriptSession(transcript_id, started_at))
    return sorted(sessions, key=lambda session: session.started_at)[:MAX_SESSIONS]


def _utc(value: object) -> datetime | None:
    # Graph sends UTC with seven fractional digits, which `fromisoformat` rejects.
    try:
        return datetime.fromisoformat(value[:19]) if isinstance(value, str) else None
    except ValueError:
        return None
