// apps/web/src/integrations/google_drive/components/sheets-logo.tsx

import type { SVGProps } from "react"

export function GoogleSheetsLogo(props: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 48 66" aria-hidden="true" focusable="false" {...props}>
      <path
        fill="#0f9d58"
        d="M29.6 0H4.4A4.4 4.4 0 0 0 0 4.4v57.2A4.4 4.4 0 0 0 4.4 66h39.2a4.4 4.4 0 0 0 4.4-4.4V18.1z"
      />
      <path fill="#87ceac" d="M29.6 0v13.7a4.4 4.4 0 0 0 4.4 4.4H48z" />
      <path
        fill="#f1f1f1"
        d="M11 32.2v19.3h26V32.2zm11.4 16.3h-8.4v-3.9h8.4zm0-6.9h-8.4v-3.9h8.4zm11.6 6.9h-8.6v-3.9H34zm0-6.9h-8.6v-3.9H34z"
      />
    </svg>
  )
}
