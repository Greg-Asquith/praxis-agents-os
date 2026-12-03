// apps/web/src/integrations/microsoft_teams/provider.ts

import { MicrosoftTeamsLogo } from "@/integrations/microsoft_teams/components/logo"
import type { IntegrationProviderUi } from "@/integrations/provider-ui"

// The account identifier is an opaque directory ID, so cards show only the account name.
export const microsoftTeamsProvider: IntegrationProviderUi = {
  contextLabel: "Account",
  externalLabel: null,
  fallbackDisplayName: "Selected account",
  Logo: MicrosoftTeamsLogo,
  name: "Microsoft Teams",
  providerKey: "microsoft_teams",
}
