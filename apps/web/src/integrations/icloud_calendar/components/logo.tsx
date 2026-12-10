// apps/web/src/integrations/icloud_calendar/components/logo.tsx

import { useId, type SVGProps } from "react"

export function ICloudCalendarLogo(props: SVGProps<SVGSVGElement>) {
  const gradient = useId()
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" {...props}>
      <defs>
        <linearGradient id={gradient} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="#3fb6ff" />
          <stop offset="1" stopColor="#0a6cf0" />
        </linearGradient>
      </defs>
      <rect width="24" height="24" rx="5.5" fill={`url(#${gradient})`} />
      <rect x="5" y="6" width="14" height="13" rx="1.8" fill="#fff" />
      <path d="M5 9.5h14" stroke="#0a6cf0" strokeWidth="1.3" />
      <path d="M8.5 4.5v3M15.5 4.5v3" stroke="#fff" strokeLinecap="round" strokeWidth="1.4" />
      <path
        d="M8.5 12.5h2M13.5 12.5h2M8.5 15.5h2"
        stroke="#0a6cf0"
        strokeLinecap="round"
        strokeWidth="1.3"
      />
    </svg>
  )
}
