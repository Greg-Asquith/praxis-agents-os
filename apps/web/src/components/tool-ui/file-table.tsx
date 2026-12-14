// apps/web/src/components/tool-ui/file-table.tsx

import type { ComponentType } from "react"
import {
  ExternalLinkIcon,
  FileIcon,
  FileImageIcon,
  FileSpreadsheetIcon,
  FileTextIcon,
  FolderIcon,
  PresentationIcon,
} from "lucide-react"

import { EmptyResult } from "@/components/tool-ui/empty-result"
import { safeHttpUrl } from "@/components/tool-ui/field-resolution"
import { DataTable, type DataColumn, type DataRow } from "@/components/ui/data-table"

export type FileKind =
  "folder" | "document" | "spreadsheet" | "presentation" | "pdf" | "image" | "file"

const KIND_ICONS: Record<FileKind, ComponentType<{ className?: string }>> = {
  document: FileTextIcon,
  file: FileIcon,
  folder: FolderIcon,
  image: FileImageIcon,
  pdf: FileTextIcon,
  presentation: PresentationIcon,
  spreadsheet: FileSpreadsheetIcon,
}

/** Files and folders in a DataTable; with `kindKey`, names carry a type icon and links open from an icon. */
export function FileTable({
  columns,
  emptyLabel = "No files or folders found.",
  exportFilename,
  hasMore,
  kindKey,
  linkLabel,
  moreLabel,
  rows,
}: {
  columns: DataColumn[]
  emptyLabel?: string
  exportFilename: string
  hasMore: boolean
  // The row key holding a FileKind; the name column then shows its icon.
  kindKey?: string
  // With kindKey, the web_url column becomes one icon link with this accessible label.
  linkLabel?: string
  moreLabel: string
  rows: DataRow[]
}) {
  const more = hasMore ? moreLabel : null
  const renderCell = kindKey
    ? (column: DataColumn, row: DataRow) => {
        if (column.key === "name") return <FileName kind={row[kindKey]} name={row["name"]} />
        if (column.key === "web_url" && linkLabel)
          return <OpenLink label={`${linkLabel}: ${String(row["name"])}`} url={row["web_url"]} />
        return null
      }
    : null
  if (rows.length === 0) {
    return <EmptyResult>{more ?? emptyLabel}</EmptyResult>
  }
  return (
    <DataTable
      columns={columns}
      exportFilename={exportFilename}
      pageSize={25}
      {...(renderCell ? { renderCell } : {})}
      rowNoun={["item", "items"]}
      rows={rows}
      truncationNote={more}
    />
  )
}

export function FileKindIcon({ className, kind }: { className: string; kind: unknown }) {
  const Icon =
    typeof kind === "string" && kind in KIND_ICONS ? KIND_ICONS[kind as FileKind] : FileIcon
  return <Icon className={className} />
}

function FileName({ kind, name }: { kind: unknown; name: unknown }) {
  return (
    <span className="flex min-w-0 items-center gap-2">
      <FileKindIcon className="text-muted-foreground size-4 shrink-0" kind={kind} />
      <span className="truncate font-medium">{typeof name === "string" ? name : "—"}</span>
    </span>
  )
}

function OpenLink({ label, url }: { label: string; url: unknown }) {
  const href = safeHttpUrl(url)
  if (!href) return null
  return (
    <a
      aria-label={label}
      className="text-link hover:bg-muted inline-flex size-7 items-center justify-center rounded-md"
      href={href}
      onClick={(event) => {
        event.stopPropagation()
      }}
      rel="noopener noreferrer"
      target="_blank"
    >
      <ExternalLinkIcon className="size-3.5" />
    </a>
  )
}
