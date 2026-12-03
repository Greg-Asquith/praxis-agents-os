// apps/web/src/integrations/microsoft_teams/presenters/transcript.tsx

import {
  TeamsTranscriptMatchesView,
  TeamsTranscriptView,
} from "@/integrations/microsoft_teams/components/transcript"
import {
  parseTranscript,
  parseTranscriptMatches,
} from "@/integrations/microsoft_teams/lib/transcript"
import { microsoftTeamsProvider } from "@/integrations/microsoft_teams/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"
import { findQuery } from "@/integrations/text-matches"

export const microsoftTeamsReadTranscriptPresenter = defineIntegrationReadPresenter(
  microsoftTeamsProvider,
  {
    ariaLabel: "Read Teams Transcript results",
    emptyLabel: "No account returned this meeting.",
    heading: "Read Teams Transcript",
    parseResult: parseTranscript,
    progressLabel: "Reading transcript…",
    render: (transcript) => <TeamsTranscriptView transcript={transcript} />,
    tool: "microsoft_teams_read_transcript",
  }
)

export const microsoftTeamsFindInTranscriptPresenter = defineIntegrationReadPresenter(
  microsoftTeamsProvider,
  {
    ariaLabel: "Find in Teams Transcript results",
    details: (args) => {
      const query = findQuery(args)
      return query === null ? [] : [{ label: "Search", value: query }]
    },
    emptyLabel: "No account returned this meeting.",
    heading: "Find in Teams Transcript",
    parseResult: parseTranscriptMatches,
    progressLabel: "Searching transcript…",
    render: (result, _entry, args) => (
      <TeamsTranscriptMatchesView query={findQuery(args)} result={result} />
    ),
    tool: "microsoft_teams_find_in_transcript",
  }
)
