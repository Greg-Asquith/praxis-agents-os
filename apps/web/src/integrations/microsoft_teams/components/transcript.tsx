// apps/web/src/integrations/microsoft_teams/components/transcript.tsx

import { EmptyResult } from "@/components/tool-ui/empty-result"
import { Badge } from "@/components/ui/badge"
import { TeamsMeetingHeading } from "@/integrations/microsoft_teams/components/meeting-heading"
import type {
  TeamsTranscript,
  TeamsTranscriptMatches,
  TranscriptLine,
} from "@/integrations/microsoft_teams/lib/transcript"
import { TextMatchList } from "@/integrations/text-match-list"
import { formatBytes } from "@/lib/format"

const NAMES_UNAVAILABLE = <Badge variant="outline">Speaker Names Unavailable</Badge>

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
        <TeamsMeetingHeading meeting={transcript} />
        <EmptyResult>{transcript.missing}</EmptyResult>
      </div>
    )
  }
  const { endOffset, offset, totalBytes } = transcript
  return (
    <div className="grid min-w-0 gap-3">
      <TeamsMeetingHeading meeting={transcript}>
        {transcript.truncated ? <Badge variant="secondary">More content available</Badge> : null}
        {transcript.speakerNames ? null : NAMES_UNAVAILABLE}
      </TeamsMeetingHeading>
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
      <TeamsMeetingHeading meeting={result}>
        {result.missing !== null || result.speakerNames ? null : NAMES_UNAVAILABLE}
      </TeamsMeetingHeading>
      {result.missing === null ? (
        <TextMatchList found={result} query={query} />
      ) : (
        <EmptyResult>{result.missing}</EmptyResult>
      )}
    </div>
  )
}
