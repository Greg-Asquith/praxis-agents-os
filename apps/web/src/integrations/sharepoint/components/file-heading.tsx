// apps/web/src/integrations/sharepoint/components/file-heading.tsx

import type { ReactNode } from "react"

import { FileHeading } from "@/components/tool-ui/file-heading"

export function SharePointFileHeading(props: {
  name: string
  webUrl: string | null
  children?: ReactNode
}) {
  return <FileHeading linkLabel="Open in SharePoint" {...props} />
}
