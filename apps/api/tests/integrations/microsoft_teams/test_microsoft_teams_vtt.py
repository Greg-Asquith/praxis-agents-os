# apps/api/tests/integrations/microsoft_teams/test_microsoft_teams_vtt.py

"""Teams transcript parsing into bounded speaker turns."""

import pytest

from integrations.microsoft_teams.operations.vtt import MAX_TURN_CHARS, parse_transcript


def test_cues_from_one_speaker_join_and_cue_ids_and_markup_are_dropped():
    lines = parse_transcript(
        b"\xef\xbb\xbfWEBVTT\n\n"
        b"NOTE recorded by Teams\n\n"
        b"0b7d5e5d-1c2a/23-0\n"
        b"00:00:16.246 --> 00:00:17.726\n"
        b"<v Dana: Example>Fish &amp; chips</v>\n\n"
        b"0b7d5e5d-1c2a/23-1\n"
        b"00:00:18.000 --> 00:00:19.000\n"
        b"<v Dana: Example>for <i>lunch</i>.</v>\n\n"
        b"01:02:03.000 --> 01:02:04.000\n"
        b"<v Kai Example>Agreed.</v>\n"
    )
    # A colon in a name would read as the end of the speaker, so it is removed.
    assert [line.text for line in lines] == [
        "[00:00:16] Dana Example: Fish & chips for lunch.",
        "[01:02:03] Kai Example: Agreed.",
    ]
    assert (lines[1].timestamp, lines[1].speaker) == ("01:02:03", "Kai Example")


def test_a_long_monologue_splits_into_bounded_turns():
    cue = b"00:00:01.000 --> 00:00:02.000\n<v Dana Example>" + b"word " * 60 + b"</v>\n\n"
    lines = parse_transcript(b"WEBVTT\n\n" + cue * 6)
    assert len(lines) > 1
    assert all(len(line.text) < MAX_TURN_CHARS + 100 for line in lines)


def test_unattributed_text_has_no_speaker_and_other_content_is_rejected():
    lines = parse_transcript(
        b"00:00:01.500 --> 00:00:04.000 \n\nHello, thanks for joining. \n\n"
        b"-00:00:04.000 --> 00:00:07.200 \n\nGlad to be here. \n"
    )
    assert [line.text for line in lines] == [
        "[00:00:01] Hello, thanks for joining. Glad to be here."
    ]
    assert lines[0].speaker is None
    assert parse_transcript(b"WEBVTT\n") == []
    with pytest.raises(ValueError, match="no cue timings"):
        parse_transcript(b"<html><body>Sign in</body></html>")
