// apps/web/src/integrations/microsoft_teams/index.ts

import type { IntegrationUiModule } from "@/integrations/contract"
import { MicrosoftTeamsConnectHelp } from "@/integrations/microsoft_teams/components/connect-help"
import { MicrosoftTeamsLogo } from "@/integrations/microsoft_teams/components/logo"
import { microsoftTeamsGetAttendancePresenter } from "@/integrations/microsoft_teams/presenters/attendance"
import { microsoftTeamsListMeetingsPresenter } from "@/integrations/microsoft_teams/presenters/meetings"
import {
  microsoftTeamsFindInTranscriptPresenter,
  microsoftTeamsReadTranscriptPresenter,
} from "@/integrations/microsoft_teams/presenters/transcript"

export default {
  catalogDescription: "Let agents read what was said in your Teams meetings and who attended.",
  ConnectHelp: MicrosoftTeamsConnectHelp,
  Logo: MicrosoftTeamsLogo,
  providerKey: "microsoft_teams",
  toolRowPresenters: [
    microsoftTeamsListMeetingsPresenter,
    microsoftTeamsReadTranscriptPresenter,
    microsoftTeamsFindInTranscriptPresenter,
    microsoftTeamsGetAttendancePresenter,
  ],
} satisfies IntegrationUiModule
