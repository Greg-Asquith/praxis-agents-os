// apps/web/src/integrations/google_drive/components/write-request.tsx

import { ExternalLinkIcon, FolderIcon } from "lucide-react"

import { FileKindIcon } from "@/components/tool-ui/file-table"
import { buttonVariants } from "@/components/ui/button"
import type { DriveFile } from "@/integrations/google_drive/lib/files"
import type { DriveWriteRequest } from "@/integrations/google_drive/lib/write-request"

/** The file a create or copy will make, and where it goes, as one row. */
export function DriveWriteRequestRow({ request }: { request: DriveWriteRequest }) {
  return (
    <section
      aria-label="New Google Drive File"
      className="flex min-w-0 flex-wrap items-center gap-3 rounded-lg border p-3"
    >
      <div className="bg-muted flex size-9 shrink-0 items-center justify-center rounded-md">
        <FileKindIcon className="text-muted-foreground size-4" kind={request.kind} />
      </div>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium">
          {request.title ?? request.source ?? "Untitled"}
        </p>
        <p className="text-muted-foreground truncate text-xs">{request.summary}</p>
      </div>
      <DriveLocation label={request.location} />
    </section>
  )
}

function DriveLocation({ label }: { label: string }) {
  return (
    <span className="bg-muted inline-flex max-w-full min-w-0 items-center gap-1.5 rounded-md px-2 py-1 text-xs">
      <FolderIcon className="text-muted-foreground size-3.5 shrink-0" />
      <span className="truncate font-medium">{label}</span>
    </span>
  )
}

/** The file a create or copy made, with a link to open it. */
export function DriveNewFile({ file, location }: { file: DriveFile; location: string | null }) {
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-3">
      <div className="bg-muted flex size-9 shrink-0 items-center justify-center rounded-md">
        <FileKindIcon className="text-muted-foreground size-4" kind={file.kind} />
      </div>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium wrap-break-word">{file.name}</p>
        <p className="text-muted-foreground text-xs">
          {[file.fileType, location].filter(Boolean).join(" · ")}
        </p>
      </div>
      {file.webUrl ? (
        <a
          className={buttonVariants({ size: "sm", variant: "outline" })}
          href={file.webUrl}
          rel="noopener noreferrer"
          target="_blank"
        >
          Open in Google Drive
          <ExternalLinkIcon className="size-3.5" />
        </a>
      ) : null}
    </div>
  )
}
