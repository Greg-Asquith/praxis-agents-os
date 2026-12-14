// apps/web/src/integrations/google_drive/components/connect-help.tsx

import { FilePlusIcon, ShieldCheckIcon, UserRoundIcon } from "lucide-react"

import { ConnectHelpCards } from "@/integrations/connect-help"

export function GoogleDriveConnectHelp() {
  return (
    <ConnectHelpCards
      items={[
        {
          body: "Agents can find and read your files and spreadsheets, save copies in your workspace Files, and create new files and copies in your Drive. They can't change, share, or delete files you already have.",
          icon: FilePlusIcon,
          title: "Read, create, and copy",
        },
        {
          body: "Sign in with the Google account whose Drive agents should use. Each person connects their own Drive.",
          icon: UserRoundIcon,
          title: "Your own Google account",
        },
        {
          body: "Your administrator turns on Google Drive and Google Sheets for agents in Google Cloud once. If connecting fails, ask them to finish that setup.",
          icon: ShieldCheckIcon,
          title: "Your administrator sets it up once",
        },
      ]}
    />
  )
}
