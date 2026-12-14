// apps/web/src/integrations/google_drive/components/connect-help.tsx

import { EyeIcon, ShieldCheckIcon, UserRoundIcon } from "lucide-react"

import { ConnectHelpCards } from "@/integrations/connect-help"

export function GoogleDriveConnectHelp() {
  return (
    <ConnectHelpCards
      items={[
        {
          body: "Agents can find and read your files, and save copies in your workspace Files. They can't change, share, or delete anything in your Drive.",
          icon: EyeIcon,
          title: "Read-only access",
        },
        {
          body: "Sign in with the Google account whose Drive agents should use. Each person connects their own Drive.",
          icon: UserRoundIcon,
          title: "Your own Google account",
        },
        {
          body: "Your administrator turns on Google Drive for agents in Google Cloud once. If connecting fails, ask them to finish that setup.",
          icon: ShieldCheckIcon,
          title: "Your administrator sets it up once",
        },
      ]}
    />
  )
}
