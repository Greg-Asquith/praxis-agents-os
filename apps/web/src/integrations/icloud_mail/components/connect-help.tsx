// apps/web/src/integrations/icloud_mail/components/connect-help.tsx

import { AtSignIcon, KeyRoundIcon, RefreshCwIcon } from "lucide-react"

import { ConnectHelpCards } from "@/integrations/connect-help"

export function ICloudMailConnectHelp() {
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
              Mail” and paste it here. Your Apple Account needs two-factor authentication.
            </>
          ),
          icon: KeyRoundIcon,
          title: "Create an app-specific password",
        },
        {
          body: "Enter your iCloud Mail address, such as name@icloud.com. If your Apple Account uses another email, use your iCloud Mail address instead. Only you can use this connection, and agents can read your mail but never mark it as read.",
          icon: AtSignIcon,
          title: "Use your iCloud Mail address",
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
