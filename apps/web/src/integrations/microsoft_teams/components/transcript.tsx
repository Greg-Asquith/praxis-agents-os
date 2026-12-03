// apps/web/src/integrations/microsoft_teams/components/transcript.tsx

import type { ReactNode } from "react"

import { EmptyResult } from "@/components/tool-ui/empty-result"
import { Badge } from "@/components/ui/badge"
import type {
  TeamsTranscript,
  TeamsTranscriptMatches,
  TranscriptLine,
} from "@/integrations/microsoft_teams/lib/transcript"
import { TextMatchList } from "@/integrations/text-match-list"
import { formatBytes, formatDateTime, formatTime } from "@/lib/format"

type Meeting = { end: string; start: string; subject: string }

// Shows the end as a time alone when the meeting ends on the day it starts.
function meetingTime({ end, start }: Meeting): string {
  const sameDay = new Date(start).toDateString() === new Date(end).toDateString()
  return `${formatDateTime(start, "full")} to ${sameDay ? formatTime(end) : formatDateTime(end, "full")}`
}

function TranscriptHeading({
  children,
  meeting,
  speakerNames,
}: {
  children?: ReactNode
  meeting: Meeting
  speakerNames: boolean
}) {
  return (
    <div className="flex min-w-0 flex-wrap items-start gap-2">
      <div className="grid min-w-0 flex-1 gap-0.5">
        <p className="text-sm font-medium wrap-break-word">{meeting.subject || "(No subject)"}</p>
        <p className="text-muted-foreground text-xs">{meetingTime(meeting)}</p>
      </div>
      {children}
      {speakerNames ? null : <Badge variant="outline">Speaker Names Unavailable</Badge>}
    </div>
  )
}

function TranscriptRow({ line }: { line: TranscriptLine }) {
  if (line.kind === "session") {
    return (
      <li className="text-muted-foreground border-b pb-1 text-xs font-medium not-first:mt-2">
        {line.label}
      </li>
    )
  }
  if (line.kind === "text") {
    return <li className="text-sm wrap-anywhere">{line.text}</li>
  }
  return (
    <li className="grid min-w-0 grid-cols-[4.5rem_minmax(0,1fr)] gap-x-2 text-sm">
      <span className="text-muted-foreground pt-0.5 font-mono text-xs tabular-nums">
        {line.timestamp}
      </span>
      <p className="min-w-0 wrap-anywhere">
        {line.speaker ? <span className="font-medium">{line.speaker}: </span> : null}
        {line.text}
      </p>
    </li>
  )
}

export function TeamsTranscriptView({ transcript }: { transcript: TeamsTranscript }) {
  if (transcript.missing !== null) {
    return (
      <div className="grid min-w-0 gap-1">
        <TranscriptHeading meeting={transcript} speakerNames />
        <EmptyResult>{transcript.missing}</EmptyResult>
      </div>
    )
  }
  const { endOffset, offset, totalBytes } = transcript
  return (
    <div className="grid min-w-0 gap-3">
      <TranscriptHeading meeting={transcript} speakerNames={transcript.speakerNames}>
        {transcript.truncated ? <Badge variant="secondary">More content available</Badge> : null}
      </TranscriptHeading>
      {offset > 0 || endOffset < totalBytes ? (
        <p className="text-muted-foreground text-xs">
          {offset === 0
            ? `Showing the first ${formatBytes(endOffset)} of ${formatBytes(totalBytes)}`
            : `Showing ${formatBytes(endOffset - offset)} starting ${formatBytes(offset)} into the transcript`}
        </p>
      ) : null}
      <ol
        aria-label="Transcript"
        className="border-border bg-muted/20 grid max-h-96 min-w-0 gap-2 overflow-auto rounded-lg border p-3"
      >
        {transcript.lines.map((line, index) => (
          <TranscriptRow key={`${line.kind}:${String(index)}`} line={line} />
        ))}
      </ol>
    </div>
  )
}

export function TeamsTranscriptMatchesView({
  query,
  result,
}: {
  query: string | null
  result: TeamsTranscriptMatches
}) {
  return (
    <div className="grid min-w-0 gap-3">
      <TranscriptHeading
        meeting={result}
        speakerNames={result.missing !== null || result.speakerNames}
      />
      {result.missing === null ? (
        <TextMatchList found={result} query={query} />
      ) : (
        <EmptyResult>{result.missing}</EmptyResult>
      )}
    </div>
  )
}
