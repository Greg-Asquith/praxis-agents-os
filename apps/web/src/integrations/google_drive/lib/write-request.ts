// apps/web/src/integrations/google_drive/lib/write-request.ts

import type { FileKind } from "@/components/tool-ui/file-table"
import { isRecord } from "@/lib/guards"

export type DriveWriteRequest = {
  action: "create" | "copy"
  kind: FileKind
  location: string
  // Where the new file comes from: a copied Drive file or an uploaded workspace File.
  source: string | null
  summary: string
  title: string | null
}

const GOOGLE_KINDS: Record<string, FileKind> = {
  "application/vnd.google-apps.document": "document",
  "application/vnd.google-apps.folder": "folder",
  "application/vnd.google-apps.presentation": "presentation",
  "application/vnd.google-apps.spreadsheet": "spreadsheet",
}

const NEW_KINDS: Record<string, { kind: FileKind; label: string }> = {
  document: { kind: "document", label: "Google Doc" },
  folder: { kind: "folder", label: "Folder" },
  presentation: { kind: "presentation", label: "Google Slides" },
  spreadsheet: { kind: "spreadsheet", label: "Google Sheet" },
  upload: { kind: "file", label: "Upload" },
}

function label(value: unknown): string | null {
  return isRecord(value) && typeof value["label"] === "string" && value["label"].trim()
    ? value["label"].trim()
    : null
}

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null
}

function createSummary(args: Record<string, unknown>, kindLabel: string, source: string | null) {
  if (args["kind"] === "upload") return `Uploads ${source ?? "a workspace File"}`
  if (args["kind"] === "folder") return `New ${kindLabel}`
  if (!text(args["text"])) return `New ${kindLabel} · Starts empty`
  return `New ${kindLabel} · Starts with ${args["kind"] === "spreadsheet" ? "CSV rows" : "text"}`
}

export function parseDriveWriteRequest(name: string, args: unknown): DriveWriteRequest | null {
  if (!isRecord(args)) return null
  const folder = label(args["folder"])
  if (name === "google_drive_copy_file") {
    const source = label(args["file"])
    const mimeType = isRecord(args["file"]) ? args["file"]["mime_type"] : null
    return {
      action: "copy",
      // Without a folder, Drive puts the copy beside the original.
      location: folder ?? "Original's folder",
      kind: (typeof mimeType === "string" ? GOOGLE_KINDS[mimeType] : undefined) ?? "file",
      source,
      summary: source ? `Copied from ${source}` : "Copy",
      title: text(args["title"]) ?? (source ? `Copy of ${source}` : null),
    }
  }
  const kind = typeof args["kind"] === "string" ? NEW_KINDS[args["kind"]] : undefined
  if (!kind) return null
  const source = label(args["source"])
  return {
    action: "create",
    location: folder ?? "My Drive",
    kind: kind.kind,
    source,
    summary: createSummary(args, kind.label, source),
    title: text(args["title"]),
  }
}
