// apps/web/src/integrations/apple-connect-help.tsx

import { AtSignIcon, KeyRoundIcon, RefreshCwIcon } from "lucide-react"

import { ConnectHelpCards } from "@/integrations/connect-help"

export function AppleConnectHelp({
  accountBody,
  accountTitle,
  passwordName,
}: {
  accountBody: string
  accountTitle: string
  passwordName: string
}) {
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
              , open Sign-In and Security, then App-Specific Passwords. Create one named “
              {passwordName}” and paste it here. Your Apple Account needs two-factor authentication.
            </>
          ),
          icon: KeyRoundIcon,
          title: "Create an app-specific password",
        },
        { body: accountBody, icon: AtSignIcon, title: accountTitle },
        {
          body: "Changing your Apple Account password cancels every app-specific password. When that happens, create a new one and replace it here. You can revoke it at Apple at any time.",
          icon: RefreshCwIcon,
          title: "Replace it after a password change",
        },
      ]}
    />
  )
}
