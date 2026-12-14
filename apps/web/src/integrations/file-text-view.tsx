// apps/web/src/integrations/file-text-view.tsx

import type { ReactNode } from "react"

import { MarkdownContent } from "@/components/markdown/markdown-content"
import { FileHeading } from "@/components/tool-ui/file-heading"

export function FileTextView({
  badges,
  linkLabel,
  markdown,
  name,
  note,
  subtitle,
  webUrl,
}: {
  badges?: ReactNode
  linkLabel: string
  markdown: string
  name: string
  note?: string | null
  subtitle?: ReactNode
  webUrl: string | null
}) {
  return (
    <div className="grid min-w-0 gap-3">
      <div className="flex min-w-0 flex-wrap items-start gap-2">
        <FileHeading linkLabel={linkLabel} name={name} webUrl={webUrl}>
          {subtitle ? (
            <p className="text-muted-foreground mt-0.5 text-xs wrap-break-word">{subtitle}</p>
          ) : null}
        </FileHeading>
        {badges}
      </div>
      {note ? <p className="text-muted-foreground text-xs">{note}</p> : null}
      <div className="border-border bg-muted/20 max-h-96 overflow-auto rounded-lg border p-3">
        <MarkdownContent content={markdown} />
      </div>
    </div>
  )
}
