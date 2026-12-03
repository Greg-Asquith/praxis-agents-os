// apps/web/src/integrations/microsoft_teams/index.ts

import type { IntegrationUiModule } from "@/integrations/contract"
import { MicrosoftTeamsConnectHelp } from "@/integrations/microsoft_teams/components/connect-help"
import { MicrosoftTeamsLogo } from "@/integrations/microsoft_teams/components/logo"

export default {
  catalogDescription: "Connect your Microsoft Teams account. Meeting tools are pending.",
  ConnectHelp: MicrosoftTeamsConnectHelp,
  Logo: MicrosoftTeamsLogo,
  providerKey: "microsoft_teams",
} satisfies IntegrationUiModule
