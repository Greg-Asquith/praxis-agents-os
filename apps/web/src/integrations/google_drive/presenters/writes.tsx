// apps/web/src/integrations/google_drive/presenters/writes.tsx

import { CheckIcon } from "lucide-react"

import { GoogleDriveFileTable } from "@/integrations/google_drive/components/file-table"
import {
  DriveNewFile,
  DriveWriteRequestRow,
} from "@/integrations/google_drive/components/write-request"
import {
  driveFileRow,
  parseDriveWriteResult,
  type DriveWriteResult,
} from "@/integrations/google_drive/lib/files"
import { parseDriveWriteRequest } from "@/integrations/google_drive/lib/write-request"
import { googleDriveProvider } from "@/integrations/google_drive/provider"
import type { ToolRowPresenter } from "@/integrations/contract"
import type { IntegrationWriteCopySpec } from "@/integrations/write-copy"
import {
  createIntegrationWritePresenter,
  defineIntegrationWriteVariant,
} from "@/integrations/write-presenter"
import { isRecord } from "@/lib/guards"

type WriteArgs = Record<string, unknown>

const CHECK = "Check Google Drive before trying again."
const CREATE = "google_drive_create_file"
const COPY = "google_drive_copy_file"

function writeArgs(value: unknown): WriteArgs | null {
  return isRecord(value) ? value : null
}

function settledFailure(result: DriveWriteResult): string | null {
  return result.outcome === "failed"
    ? (result.detail ?? "Google Drive didn't make the file.")
    : null
}

function renderWrite(tool: string) {
  return (result: DriveWriteResult, args: WriteArgs | null) => {
    const request = parseDriveWriteRequest(tool, args)
    return (
      <div className="grid min-w-0 gap-3">
        {result.file ? (
          <DriveNewFile file={result.file} location={request?.location ?? null} />
        ) : null}
        {result.file && request?.action === "copy" && request.source ? (
          <p className="text-muted-foreground text-xs">
            Copied from <span className="text-foreground font-medium">{request.source}</span>. The
            original doesn&apos;t change.
          </p>
        ) : null}
        {result.confirmedWith ? (
          <p className="text-muted-foreground flex items-center gap-1.5 text-xs">
            <CheckIcon className="text-success size-3.5 shrink-0" />
            Google Drive asked first. You chose “{result.confirmedWith}”.
          </p>
        ) : null}
        {result.outcome === "unverified" ? (
          <div className="grid gap-1.5">
            <p className="text-xs font-medium">Possible Matches</p>
            <GoogleDriveFileTable
              emptyLabel="Google Drive shows no new file with this title yet."
              hasMore={false}
              moreLabel=""
              rows={result.candidates.map(driveFileRow)}
            />
          </div>
        ) : null}
      </div>
    )
  }
}

function details(tool: string) {
  return (args: WriteArgs | null) => {
    const request = parseDriveWriteRequest(tool, args)
    if (!request) return []
    return [
      ...(request.title ? [{ label: "File", value: request.title }] : []),
      { label: "Folder", value: request.location },
    ]
  }
}

function variant(
  tool: string,
  prompt: string,
  effect: IntegrationWriteCopySpec["effect"],
  verb: IntegrationWriteCopySpec["verb"]
) {
  return defineIntegrationWriteVariant(googleDriveProvider, {
    approval: { parseArgs: writeArgs, prompt },
    copy: { check: CHECK, effect, object: "file", verb },
    details: details(tool),
    parseResult: parseDriveWriteResult,
    renderOutcome: renderWrite(tool),
    renderUnverifiedOutcome: renderWrite(tool),
    settledFailure,
    settledUnverified: (result: DriveWriteResult) => result.outcome === "unverified",
  })
}

export const googleDriveWritesPresenter: ToolRowPresenter = {
  ...createIntegrationWritePresenter({
    variants: {
      [CREATE]: variant(
        CREATE,
        "Create this in Google Drive. Nothing already in Drive changes.",
        "created",
        "Create"
      ),
      [COPY]: variant(
        COPY,
        "Make a copy of this file in Google Drive. The original doesn't change.",
        "copied",
        "Copy"
      ),
    },
  }),
  renderVendorSummary: (activity) => {
    const request = parseDriveWriteRequest(activity.name, activity.args)
    return request ? <DriveWriteRequestRow request={request} /> : null
  },
}
