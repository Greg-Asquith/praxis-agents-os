// apps/web/src/integrations/microsoft-connect-help.tsx

import { appConfig } from "@/integrations/contract"
import { Layers3Icon, ShieldCheckIcon, UnplugIcon } from "lucide-react"

import { ConnectHelpCards, type ConnectHelpItem } from "@/integrations/connect-help"

export function MicrosoftConnectHelp({
  extraItems,
  provider,
}: {
  extraItems?: ConnectHelpItem[]
  provider: { display_name: string }
}) {
  return (
    <ConnectHelpCards
      items={[
        {
          body: `Before you connect ${provider.display_name}, your organisation's administrator sets up and approves the service. If sign-in mentions approval or assignment, ask them to finish that setup.`,
          icon: ShieldCheckIcon,
          title: "Your administrator approves access once",
        },
        {
          body: `Connecting ${provider.display_name} doesn't connect your other Microsoft services automatically. Add only the services you want agents to use.`,
          icon: Layers3Icon,
          title: "Connect each service separately",
        },
        {
          body: (
            <>
              After you remove this connection from {appConfig.shortName}, you can also remove the
              application from your{" "}
              <a
                className="text-foreground underline underline-offset-4"
                href="https://myapps.microsoft.com"
                rel="noreferrer"
                target="_blank"
              >
                Microsoft Apps portal
              </a>
              .
            </>
          ),
          icon: UnplugIcon,
          title: "Remove Microsoft access separately",
        },
        ...(extraItems ?? []),
      ]}
    />
  )
}
