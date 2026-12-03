// apps/web/src/integrations/microsoft_teams/components/logo.tsx

import type { SVGProps } from "react"

import teamsLogoUrl from "./teams.svg"

export function MicrosoftTeamsLogo(props: SVGProps<SVGSVGElement>) {
  return (
    <svg aria-hidden="true" focusable="false" viewBox="0 0 24 24" {...props}>
      <image href={teamsLogoUrl} width="24" height="24" />
    </svg>
  )
}
