# apps/api/integrations/microsoft_teams/operations/find_in_transcript.py

"""Finds literal text in a meeting occurrence's transcript."""

import re

from services.integrations.microsoft_graph import MicrosoftGraphClient

from .read_transcript_content import read_transcript_content
from .utils import untrusted

EXCERPT_CONTEXT_CHARS = 120


async def find_in_transcript(
    client: MicrosoftGraphClient, *, event_id: str, query: str, limit: int
) -> dict:
    """Returns the speaker turns that contain the text, with the byte offset each starts at."""
    transcript = await read_transcript_content(client, event_id=event_id)
    pattern = re.compile(re.escape(query), re.IGNORECASE)
    matches: list[dict] = []
    has_more = False
    offset = 0
    for line in transcript.lines:
        # A session heading is not something anyone said.
        found = pattern.search(line.text) if line.timestamp else None
        if found and len(matches) == limit:
            has_more = True
            break
        if found:
            excerpt = line.text[
                max(0, found.start() - EXCERPT_CONTEXT_CHARS) : found.end() + EXCERPT_CONTEXT_CHARS
            ]
            matches.append(
                {
                    "offset": offset,
                    "excerpt": untrusted("teams_transcript", event_id, excerpt),
                    "timestamp": line.timestamp,
                    "speaker": (
                        untrusted("teams_transcript", event_id, line.speaker)
                        if line.speaker
                        else None
                    ),
                }
            )
        offset += len(line.text.encode("utf-8")) + 1
    return {
        **transcript.metadata(event_id=event_id),
        "total_bytes": len(transcript.markdown.encode("utf-8")),
        "matches": matches,
        "count": len(matches),
        "has_more": has_more,
    }
