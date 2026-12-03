// apps/web/src/integrations/microsoft_teams/index.ts

import type { IntegrationUiModule } from "@/integrations/contract"
import { MicrosoftTeamsConnectHelp } from "@/integrations/microsoft_teams/components/connect-help"
import { MicrosoftTeamsLogo } from "@/integrations/microsoft_teams/components/logo"
import { microsoftTeamsListMeetingsPresenter } from "@/integrations/microsoft_teams/presenters/meetings"
import {
  microsoftTeamsFindInTranscriptPresenter,
  microsoftTeamsReadTranscriptPresenter,
} from "@/integrations/microsoft_teams/presenters/transcript"

export default {
  catalogDescription: "Let agents read what was said in your Teams meetings.",
  ConnectHelp: MicrosoftTeamsConnectHelp,
  Logo: MicrosoftTeamsLogo,
  providerKey: "microsoft_teams",
  toolRowPresenters: [
    microsoftTeamsListMeetingsPresenter,
    microsoftTeamsReadTranscriptPresenter,
    microsoftTeamsFindInTranscriptPresenter,
  ],
} satisfies IntegrationUiModule
