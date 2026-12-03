# apps/api/integrations/microsoft_teams/operations/vtt.py

"""Turns a Teams WebVTT transcript into compact speaker turns."""

import html
import re
from collections.abc import Iterator
from dataclasses import dataclass

MAX_TURN_CHARS = 800
MAX_SPEAKER_CHARS = 200
_TIMING = re.compile(r"(-?)(\d{2,3}):(\d{2}):(\d{2})[.,]\d{3}\s+-->\s+\S")
_VOICE = re.compile(r"<v(?:\.[^\s>]*)?[ \t]+([^>]*)>")
_TAG = re.compile(r"<[^>]*>")


@dataclass(frozen=True)
class TranscriptLine:
    """One line of transcript text; a session header has no timestamp."""

    text: str
    timestamp: str | None = None
    speaker: str | None = None


def parse_transcript(data: bytes) -> list[TranscriptLine]:
    """Returns one `[HH:MM:SS] Speaker: text` line per speaker turn.

    Consecutive cues from one speaker join into a turn of up to `MAX_TURN_CHARS`. A cue
    without a `<v Speaker>` tag, as in the unattributed format, has no speaker.

    Raises:
        ValueError: If the content has no cue timings and is not an empty WebVTT file.
    """
    content = data.decode("utf-8", errors="replace").lstrip("﻿")
    turns: list[list[str | None]] = []
    for timestamp, speaker, words in _cues(content):
        last = turns[-1] if turns else None
        if last and last[1] == speaker and len(last[2]) + len(words) < MAX_TURN_CHARS:
            last[2] = f"{last[2]} {words}"
        else:
            turns.append([timestamp, speaker, words])
    if not turns and content.strip() and not content.lstrip().startswith("WEBVTT"):
        raise ValueError("The transcript has no cue timings")
    return [
        TranscriptLine(
            text=f"[{timestamp}] {speaker}: {words}" if speaker else f"[{timestamp}] {words}",
            timestamp=timestamp,
            speaker=speaker,
        )
        for timestamp, speaker, words in turns
    ]


def _cues(content: str) -> Iterator[tuple[str, str | None, str]]:
    timestamp: str | None = None
    parts: list[str] = []
    # A line after a blank line is cue text, or a cue ID when a timing line follows it.
    held: str | None = None
    after_blank = True
    in_note = False
    for raw in content.splitlines():
        line = raw.strip()
        timing = _TIMING.match(line)
        if timing:
            if held and " " in held:
                parts.append(held)
            if timestamp is not None and (cue := _cue(timestamp, parts)):
                yield cue
            sign, hours, minutes, seconds = timing.groups()
            timestamp, parts, held = f"{sign}{hours}:{minutes}:{seconds}", [], None
        elif not line:
            if held:
                parts.append(held)
            held, in_note = None, False
        elif in_note or timestamp is None:
            pass
        elif after_blank and line.startswith("NOTE"):
            in_note = True
        elif after_blank:
            held = line
        else:
            if held:
                parts.append(held)
            held = None
            parts.append(line)
        after_blank = not line
    if held:
        parts.append(held)
    if timestamp is not None and (cue := _cue(timestamp, parts)):
        yield cue


def _cue(timestamp: str, parts: list[str]) -> tuple[str, str | None, str] | None:
    payload = " ".join(parts)
    voice = _VOICE.search(payload)
    # A colon ends the speaker in a rendered line, so a name can't contain one.
    speaker = (
        " ".join(html.unescape(voice.group(1)).replace(":", " ").split())[:MAX_SPEAKER_CHARS]
        if voice
        else ""
    )
    words = " ".join(html.unescape(_TAG.sub("", payload)).split())
    return (timestamp, speaker or None, words) if words else None
