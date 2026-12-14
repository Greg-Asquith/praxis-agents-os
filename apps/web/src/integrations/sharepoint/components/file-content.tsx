// apps/web/src/integrations/sharepoint/components/file-content.tsx

import { Badge } from "@/components/ui/badge"
import { FileTextView } from "@/integrations/file-text-view"
import type { SharePointFileContent } from "@/integrations/sharepoint/lib/file-content"
import { formatBytes } from "@/lib/format"

export function SharePointFileView({ file }: { file: SharePointFileContent }) {
  const windowed = file.offset > 0 || file.endOffset < file.totalBytes
  return (
    <FileTextView
      badges={
        <>
          {file.truncated ? <Badge variant="secondary">More content available</Badge> : null}
          {file.limitReached ? <Badge variant="warning">File size limit reached</Badge> : null}
        </>
      }
      linkLabel="Open in SharePoint"
      markdown={file.markdown}
      name={file.name}
      note={
        windowed
          ? file.offset === 0
            ? `Showing the first ${formatBytes(file.endOffset)} of ${formatBytes(file.totalBytes)}`
            : `Showing ${formatBytes(file.endOffset - file.offset)} starting ${formatBytes(file.offset)} into the file`
          : null
      }
      subtitle={`${file.contentType} · ${formatBytes(file.sizeBytes)}`}
      webUrl={file.webUrl}
    />
  )
}
