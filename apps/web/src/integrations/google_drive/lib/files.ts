// apps/web/src/integrations/google_drive/lib/files.ts

import { safeHttpUrl } from "@/components/tool-ui/field-resolution"
import type { FileKind } from "@/components/tool-ui/file-table"
import { parseSavedFile, type SavedFile } from "@/components/tool-ui/saved-file"
import { nodeText } from "@/components/tool-ui/untrusted-node"
import type { DataRow } from "@/components/ui/data-table-model"
import { isNonNegativeInteger, isNullableString, isOneOf, isRecord } from "@/lib/guards"

const FILE_KINDS = new Set<string>([
  "folder",
  "document",
  "spreadsheet",
  "presentation",
  "pdf",
  "image",
  "file",
])

export type DriveFile = {
  fileType: string
  kind: FileKind
  modifiedAt: string | null
  name: string
  owner: string | null
  webUrl: string | null
}

type DriveGrantee = {
  email: string | null
  name: string
  role: string
}

export type DriveFileDetails = DriveFile & {
  createdAt: string | null
  description: string | null
  lastModifiedBy: string | null
  sharedWith: DriveGrantee[]
  sharedWithTruncated: boolean
  visibility: string | null
}

export type DriveFileText = {
  comments: DriveComment[] | null
  image: { fileId: string; revisionId: string } | null
  name: string
  text: string
  totalBytes: number
  truncated: boolean
  webUrl: string | null
}

export type DriveSavedFile = SavedFile & { source: DriveFile }

export type DriveWriteResult = {
  action: "create" | "copy"
  candidates: DriveFile[]
  confirmedWith: string | null
  detail: string | null
  errorCode: string | null
  file: DriveFile | null
  outcome: "applied" | "failed" | "unverified"
}

type DrivePost = { author: string; id: string | null; text: string }

export type DriveComment = DrivePost & {
  replies: DrivePost[]
  resolved: boolean
}

const WRITE_ACTIONS = new Set(["create", "copy"] as const)
const WRITE_OUTCOMES = new Set(["applied", "failed", "unverified"] as const)

const ROLE_LABELS: Record<string, string> = {
  commenter: "Commenter",
  fileOrganizer: "Content manager",
  organizer: "Manager",
  owner: "Owner",
  reader: "Viewer",
  writer: "Editor",
}

function optionalText(value: unknown): string | null | undefined {
  if (value === null) return null
  return typeof value === "string" ? value : (nodeText(value) ?? undefined)
}

function driveFile(value: unknown): DriveFile | null {
  if (
    !isRecord(value) ||
    typeof value["file_type"] !== "string" ||
    typeof value["kind"] !== "string" ||
    !FILE_KINDS.has(value["kind"])
  )
    return null
  const name = nodeText(value["name"])
  const owner = optionalText(value["owner"])
  const modifiedAt = optionalText(value["modified_at"])
  if (name === null || owner === undefined || modifiedAt === undefined) return null
  return {
    fileType: value["file_type"],
    kind: value["kind"] as FileKind,
    modifiedAt,
    name,
    owner,
    webUrl: safeHttpUrl(value["web_url"]),
  }
}

export function parseDriveFiles(value: unknown): { rows: DataRow[]; hasMore: boolean } | null {
  if (
    !isRecord(value) ||
    !Array.isArray(value["files"]) ||
    typeof value["has_more"] !== "boolean" ||
    !isNonNegativeInteger(value["count"])
  )
    return null
  const files = driveFiles(value["files"])
  if (!files || files.length > 50 || files.length !== value["count"]) return null
  return { rows: files.map(driveFileRow), hasMore: value["has_more"] }
}

function driveFiles(value: unknown[]): DriveFile[] | null {
  const files = value.map(driveFile)
  return files.some((file) => file === null) ? null : files.filter((file) => file !== null)
}

export function driveFileRow(file: DriveFile): DataRow {
  return {
    file_type: file.fileType,
    kind: file.kind,
    modified_at: file.modifiedAt,
    name: file.name,
    owner: file.owner,
    web_url: file.webUrl,
  }
}

function grantee(value: unknown): DriveGrantee | null {
  if (!isRecord(value) || typeof value["role"] !== "string") return null
  const name = optionalText(value["display_name"])
  const email = value["email"]
  if (name === undefined || (email !== null && typeof email !== "string")) return null
  const fallback = value["type"] === "anyone" ? "Anyone with the link" : "Someone"
  return { email, name: name ?? fallback, role: ROLE_LABELS[value["role"]] ?? value["role"] }
}

export function parseDriveFileDetails(value: unknown): DriveFileDetails | null {
  const file = driveFile(value)
  if (!file || !isRecord(value) || !Array.isArray(value["shared_with"])) return null
  const sharedWith = value["shared_with"].map(grantee)
  const description = optionalText(value["description"])
  const lastModifiedBy = optionalText(value["last_modified_by"])
  const createdAt = optionalText(value["created_at"])
  const visibility = optionalText(value["visibility"])
  if (
    sharedWith.some((item) => item === null) ||
    description === undefined ||
    lastModifiedBy === undefined ||
    createdAt === undefined ||
    visibility === undefined ||
    typeof value["shared_with_truncated"] !== "boolean"
  )
    return null
  return {
    ...file,
    createdAt,
    description,
    lastModifiedBy,
    sharedWith: sharedWith.filter((item) => item !== null),
    sharedWithTruncated: value["shared_with_truncated"],
    visibility,
  }
}

function post(value: unknown): DrivePost | null {
  if (!isRecord(value)) return null
  const author = nodeText(value["author"])
  const text = nodeText(value["text"])
  const id = value["id"]
  if (author === null || text === null || (id !== null && typeof id !== "string")) return null
  return { author, id, text }
}

function comment(value: unknown): DriveComment | null {
  const head = post(value)
  if (!head || !isRecord(value) || typeof value["resolved"] !== "boolean") return null
  if (!Array.isArray(value["replies"])) return null
  const replies = value["replies"].map(post)
  if (replies.some((reply) => reply === null)) return null
  return {
    ...head,
    replies: replies.filter((reply) => reply !== null),
    resolved: value["resolved"],
  }
}

export function parseDriveFileText(value: unknown): DriveFileText | null {
  if (
    !isRecord(value) ||
    typeof value["truncated"] !== "boolean" ||
    !isNonNegativeInteger(value["total_bytes"])
  )
    return null
  const name = nodeText(value["name"])
  const text = nodeText(value["text"])
  if (name === null || text === null) return null
  let comments: DriveComment[] | null = null
  if (value["comments"] !== null && value["comments"] !== undefined) {
    if (!Array.isArray(value["comments"])) return null
    const parsed = value["comments"].map(comment)
    if (parsed.some((item) => item === null)) return null
    comments = parsed.filter((item) => item !== null)
  }
  return {
    comments,
    image: driveImage(value["image"]),
    name,
    text,
    totalBytes: value["total_bytes"],
    truncated: value["truncated"],
    webUrl: safeHttpUrl(value["web_url"]),
  }
}

function driveImage(value: unknown): DriveFileText["image"] {
  if (!isRecord(value)) return null
  const fileId = value["file_id"]
  const revisionId = value["revision_id"]
  return typeof fileId === "string" && typeof revisionId === "string"
    ? { fileId, revisionId }
    : null
}

export function parseDriveSavedFile(value: unknown): DriveSavedFile | null {
  const saved = parseSavedFile(value)
  const source = isRecord(value) ? driveFile(value["source"]) : null
  return saved && source ? { ...saved, source } : null
}

export function parseDriveWriteResult(value: unknown): DriveWriteResult | null {
  if (
    !isRecord(value) ||
    !isOneOf(WRITE_ACTIONS, value["action"]) ||
    !isOneOf(WRITE_OUTCOMES, value["outcome"]) ||
    !Array.isArray(value["candidates"]) ||
    !isNullableString(value["error_code"]) ||
    !isNullableString(value["detail"])
  )
    return null
  const file = value["file"] === null ? null : driveFile(value["file"])
  const candidates = driveFiles(value["candidates"])
  if ((value["file"] !== null && file === null) || candidates === null) return null
  if (value["outcome"] === "applied" && file === null) return null
  return {
    action: value["action"],
    candidates,
    confirmedWith: typeof value["confirmed_with"] === "string" ? value["confirmed_with"] : null,
    detail: value["detail"],
    errorCode: value["error_code"],
    file,
    outcome: value["outcome"],
  }
}
