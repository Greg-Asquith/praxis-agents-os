// apps/web/src/integrations/microsoft_teams/lib/transcript.ts

import { nodeText } from "@/components/tool-ui/untrusted-node"
import { parseTextMatches, type TextMatches } from "@/integrations/text-matches"
import { isDateTimeString, isNonNegativeInteger, isRecord } from "@/lib/guards"

export type TranscriptLine =
  | { kind: "session"; label: string }
  | { kind: "text"; text: string }
  | { kind: "turn"; speaker: string | null; text: string; timestamp: string }

type TranscriptSummary = {
  /** When the meeting was scheduled to end, as an instant. */
  end: string
  /** Why there is nothing to show, when the meeting has no transcript. */
  missing: string | null
  speakerNames: boolean
  /** When the meeting was scheduled to start, as an instant. */
  start: string
  subject: string
}

export type TeamsTranscript = TranscriptSummary & {
  endOffset: number
  lines: TranscriptLine[]
  offset: number
  totalBytes: number
  truncated: boolean
}

export type TeamsTranscriptMatches = TranscriptSummary & TextMatches

const TURN = /^\[(-?\d{2,3}:\d{2}:\d{2})\] (.*)$/
const MAX_SPEAKER_CHARS = 200

function summary(value: Record<string, unknown>): TranscriptSummary | null {
  const subject = nodeText(value["subject"])
  const { detail, end, outcome, start } = value
  if (
    subject === null ||
    !isDateTimeString(start) ||
    !isDateTimeString(end) ||
    (outcome !== "transcript" && outcome !== "no_transcript")
  )
    return null
  return {
    end,
    missing:
      outcome === "transcript"
        ? null
        : typeof detail === "string"
          ? detail
          : "No transcript was found for this meeting.",
    speakerNames: value["speaker_names"] === true,
    start,
    subject,
  }
}

// A window can start or end inside a line, so text that isn't a whole turn is kept as it is.
function transcriptLine(line: string, speakerNames: boolean): TranscriptLine {
  if (line.startsWith("## ")) return { kind: "session", label: line.slice(3) }
  const turn = TURN.exec(line)
  if (!turn) return { kind: "text", text: line }
  const [, timestamp = "", rest = ""] = turn
  const split = speakerNames ? rest.indexOf(": ") : -1
  return split > 0 && split <= MAX_SPEAKER_CHARS
    ? { kind: "turn", speaker: rest.slice(0, split), text: rest.slice(split + 2), timestamp }
    : { kind: "turn", speaker: null, text: rest, timestamp }
}

export function parseTranscript(value: unknown): TeamsTranscript | null {
  if (!isRecord(value)) return null
  const base = summary(value)
  const markdown = nodeText(value["markdown"])
  const offset = value["offset"]
  const endOffset = value["end_offset"]
  const totalBytes = value["total_bytes"]
  if (
    base === null ||
    markdown === null ||
    !isNonNegativeInteger(offset) ||
    !isNonNegativeInteger(endOffset) ||
    !isNonNegativeInteger(totalBytes) ||
    offset > endOffset ||
    endOffset > totalBytes
  )
    return null
  return {
    ...base,
    endOffset,
    lines: markdown
      .split("\n")
      .filter((line) => line.trim() !== "")
      .map((line) => transcriptLine(line, base.speakerNames)),
    offset,
    totalBytes,
    truncated: value["truncated"] === true,
  }
}

function matchCaption(value: unknown): string | null {
  if (!isRecord(value)) return null
  const parts = [value["timestamp"], nodeText(value["speaker"])].filter(
    (part): part is string => typeof part === "string" && part !== ""
  )
  return parts.length > 0 ? parts.join(" · ") : null
}

export function parseTranscriptMatches(value: unknown): TeamsTranscriptMatches | null {
  if (!isRecord(value)) return null
  const base = summary(value)
  // Total bytes is zero without a transcript, which the shared match check accepts when empty.
  const found = parseTextMatches(value)
  if (base === null || found === null || !Array.isArray(value["matches"])) return null
  const raw: unknown[] = value["matches"]
  return {
    ...base,
    ...found,
    matches: found.matches.map((match, index) => {
      const caption = matchCaption(raw[index])
      return caption === null ? match : { ...match, caption }
    }),
  }
}
