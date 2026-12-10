// apps/web/src/integrations/icloud_mail/components/logo.tsx

import { useId, type SVGProps } from "react"

export function ICloudMailLogo(props: SVGProps<SVGSVGElement>) {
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
      <rect x="4.5" y="7" width="15" height="10.5" rx="1.6" fill="#fff" />
      <path
        d="M5 7.8 12 13l7-5.2"
        fill="none"
        stroke="#0a6cf0"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth="1.3"
      />
    </svg>
  )
}
