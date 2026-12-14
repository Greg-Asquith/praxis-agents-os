// apps/web/src/components/tool-ui/file-heading.tsx

import type { ReactNode } from "react"

export function FileHeading({
  children,
  linkLabel,
  name,
  webUrl,
}: {
  children?: ReactNode
  linkLabel: string
  name: string
  webUrl: string | null
}) {
  return (
    <div className="min-w-0 flex-1">
      <p className="text-sm font-medium wrap-break-word">{name}</p>
      {children}
      {webUrl ? (
        <a
          className="text-link hover:text-primary text-xs underline underline-offset-2"
          href={webUrl}
          rel="noopener noreferrer"
          target="_blank"
        >
          {linkLabel}
        </a>
      ) : null}
    </div>
  )
}
