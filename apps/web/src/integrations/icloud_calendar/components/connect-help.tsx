// apps/web/src/integrations/icloud_calendar/components/connect-help.tsx

import { AtSignIcon, KeyRoundIcon, RefreshCwIcon } from "lucide-react"

import { ConnectHelpCards } from "@/integrations/connect-help"

export function ICloudCalendarConnectHelp() {
  return (
    <ConnectHelpCards
      items={[
        {
          body: (
            <>
              Sign in at{" "}
              <a
                className="text-foreground underline underline-offset-4"
                href="https://account.apple.com"
                rel="noreferrer"
                target="_blank"
              >
                account.apple.com
              </a>
              , open Sign-In and Security, then App-Specific Passwords. Create one named “Praxis
              Calendar” and paste it here. Your Apple Account needs two-factor authentication.
            </>
          ),
          icon: KeyRoundIcon,
          title: "Create an app-specific password",
        },
        {
          body: "Enter the email you sign in to your Apple Account with. After connecting, choose which calendars agents can see. Only you can use this connection, and agents can read events but never change them.",
          icon: AtSignIcon,
          title: "Use your Apple Account email",
        },
        {
          body: "Changing your Apple Account password cancels every app-specific password. When that happens, create a new one and replace it here. You can revoke it at Apple at any time.",
          icon: RefreshCwIcon,
          title: "Replace it after a password change",
        },
      ]}
    />
  )
}
