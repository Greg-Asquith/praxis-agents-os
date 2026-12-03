# apps/api/integrations/microsoft_teams/operations/read_transcript_window.py

"""Reads one character-aligned window of a meeting occurrence's transcript."""

from services.integrations.microsoft_graph import MicrosoftGraphClient
from utils.text_window import TextWindowError, utf8_window

from .read_transcript_content import read_transcript_content
from .utils import teams_error, untrusted


async def read_transcript_window(
    client: MicrosoftGraphClient, *, event_id: str, offset: int, max_bytes: int
) -> dict:
    transcript = await read_transcript_content(client, event_id=event_id)
    result = transcript.metadata(event_id=event_id)
    # An absent transcript is an answer, so any offset reads as an empty window.
    data = transcript.markdown.encode("utf-8")
    try:
        window = utf8_window(data, offset=offset if data else 0, max_bytes=max_bytes)
    except TextWindowError as exc:
        raise teams_error(str(exc), "invalid_offset", operation="read_transcript") from None
    truncated = window.end_offset < window.total_bytes
    result.update(
        markdown=untrusted("teams_transcript", event_id, window.content),
        offset=window.offset,
        end_offset=window.end_offset,
        total_bytes=window.total_bytes,
        truncated=truncated,
        hint=(
            f"Showing bytes {window.offset}-{window.end_offset} of {window.total_bytes}; "
            f"call microsoft_teams_read_transcript again with offset={window.end_offset}, "
            "or use microsoft_teams_find_in_transcript to jump to specific text."
            if truncated
            else None
        ),
    )
    return result
