// apps/web/src/integrations/google_drive/components/file-details.tsx

import { appConfig } from "@/integrations/contract"
import { FileHeading } from "@/components/tool-ui/file-heading"
import { Badge } from "@/components/ui/badge"
import { DataTable } from "@/components/ui/data-table"
import type { DriveFileDetails } from "@/integrations/google_drive/lib/files"
import { formatDateTime } from "@/lib/format"

const SHARING_COLUMNS = [
  { key: "name", label: "Shared With", kind: "text" as const, width: 200 },
  { key: "email", label: "Email", kind: "text" as const, width: 240 },
  { key: "role", label: "Role", kind: "text" as const, width: 120 },
]

export function GoogleDriveFileDetails({ file }: { file: DriveFileDetails }) {
  const modified = file.modifiedAt
    ? `Modified ${formatDateTime(file.modifiedAt)}${file.lastModifiedBy ? ` by ${file.lastModifiedBy}` : ""}`
    : null
  const facts = [file.fileType, file.owner ? `Owned by ${file.owner}` : null, modified]
    .filter(Boolean)
    .join(" · ")
  return (
    <div className="grid min-w-0 gap-3">
      <FileHeading linkLabel="Open in Google Drive" name={file.name} webUrl={file.webUrl}>
        <p className="text-muted-foreground mt-0.5 text-xs wrap-break-word">{facts}</p>
      </FileHeading>
      {file.visibility ? (
        <div>
          <Badge variant="secondary">{file.visibility}</Badge>
        </div>
      ) : null}
      {file.description ? (
        <p className="text-muted-foreground text-xs wrap-break-word">{file.description}</p>
      ) : null}
      <DataTable
        columns={SHARING_COLUMNS}
        exportFilename="google-drive-sharing.csv"
        rowNoun={["person", "people"]}
        pageSize={25}
        rows={file.sharedWith.map((grantee) => ({ ...grantee }))}
        truncationNote={
          file.sharedWithTruncated
            ? `Shared with more people than ${appConfig.shortName} lists.`
            : null
        }
      />
    </div>
  )
}
