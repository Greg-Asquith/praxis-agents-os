// apps/web/src/integrations/microsoft_teams/components/connect-help.tsx

import { CaptionsIcon } from "lucide-react"

import { MicrosoftConnectHelp } from "@/integrations/microsoft-connect-help"

export function MicrosoftTeamsConnectHelp({ provider }: { provider: { display_name: string } }) {
  return (
    <MicrosoftConnectHelp
      extraItems={[
        {
          body: "Your administrator also lets apps read meeting transcripts in the Teams meeting settings, and turns on speaker names so a transcript shows who said what. Only meetings that were transcribed in Teams have a transcript.",
          icon: CaptionsIcon,
          title: "Transcripts need two Teams settings",
        },
      ]}
      provider={provider}
    />
  )
}
