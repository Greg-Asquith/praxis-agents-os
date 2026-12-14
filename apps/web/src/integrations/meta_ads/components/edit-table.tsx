// apps/web/src/integrations/meta_ads/components/edit-table.tsx

import { useMemo, useState, type ReactNode } from "react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { DataTable, type DataColumn, type DataRow } from "@/components/ui/data-table"
import { CancelCell } from "@/integrations/ads/components/cancel-cell"
import { EditButton } from "@/integrations/ads/components/edit-button"
import { pluralize } from "@/lib/format"

// Below this many rows the table's search only adds noise.
const SEARCH_FROM = 10

export type EditTableRow = {
  // Shown in the optional extra column, such as a targeting change's audience.
  extra?: ReactNode
  id: string
  included: boolean
  name: string
  // The first thing wrong with the proposed change, if anything.
  problem: string | null
  // A short line on what this change does.
  summary: string
}

/** The objects a change card edits; Edit opens one's settings, and a change can be cancelled. */
export function EditTable({
  ariaLabel,
  disabled,
  extraLabel,
  noun,
  onCancel,
  onEdit,
  onUndo,
  rows,
  footnote,
}: {
  ariaLabel: string
  disabled: boolean
  // Heading for the optional extra column; leave unset to hide it.
  extraLabel?: string
  // What the rows are, such as "Ad Set".
  noun: string
  onCancel: (id: string) => void
  onEdit: (id: string) => void
  onUndo: (id: string) => void
  rows: readonly EditTableRow[]
  // Shown under the table.
  footnote?: string
}) {
  const [onlyProblems, setOnlyProblems] = useState(false)
  const problems = rows.filter((row) => row.included && row.problem).length
  // The toggle leaves with the last problem, so the filter can't outlive it.
  const filtered = onlyProblems && problems > 0
  const columns = useMemo<DataColumn[]>(
    () => [
      { key: "name", kind: "text", label: noun, width: 200 },
      { key: "summary", kind: "text", label: "What Changes", width: "auto" },
      ...(extraLabel
        ? [{ key: "extra", kind: "text", label: extraLabel, width: 160 } as const]
        : []),
      { key: "check", kind: "text", label: "Check", width: 120 },
      { key: "actions", kind: "text", label: "Settings", width: 128 },
    ],
    [extraLabel, noun]
  )
  const tableRows = useMemo<DataRow[]>(
    () =>
      rows.flatMap((row) => {
        const problem = row.included ? row.problem : null
        if (filtered && !problem) return []
        return [
          {
            key: row.id,
            name: row.name,
            summary: row.included ? row.summary : "Left as it is",
            check: !row.included ? "Cancelled" : (problem ?? "Ready"),
            problem: problem ? "yes" : "no",
            included: row.included ? "yes" : "no",
            extra: "",
            actions: "",
          },
        ]
      }),
    [filtered, rows]
  )
  return (
    <div className="grid min-w-0 gap-2">
      {problems > 0 ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-destructive text-sm font-medium">
            {problems} {pluralize(problems, "change")} to fix before you can approve.
          </p>
          <Button
            aria-pressed={filtered}
            onClick={() => {
              setOnlyProblems(!onlyProblems)
            }}
            size="sm"
            type="button"
            variant="outline"
          >
            {filtered ? "Show All" : "Show Only Problems"}
          </Button>
        </div>
      ) : null}
      <div aria-label={ariaLabel} role="group">
        <DataTable
          columns={columns}
          pageSize={25}
          renderCell={(column, row) => {
            const id = String(row["key"])
            const included = row["included"] === "yes"
            if (column.key === "name")
              return (
                <span className="block font-medium wrap-anywhere whitespace-normal">
                  {String(row["name"])}
                </span>
              )
            if (column.key === "summary")
              return (
                <span
                  className={
                    included
                      ? "block text-sm whitespace-normal"
                      : "text-muted-foreground block text-sm whitespace-normal"
                  }
                >
                  {String(row["summary"])}
                </span>
              )
            if (column.key === "extra") return rows.find((item) => item.id === id)?.extra ?? null
            if (column.key === "check") {
              if (!included) return <Badge variant="secondary">Cancelled</Badge>
              return row["problem"] === "yes" ? (
                <span className="text-destructive block text-sm whitespace-normal">
                  {String(row["check"])}
                </span>
              ) : (
                <Badge variant="success">Ready</Badge>
              )
            }
            if (column.key !== "actions") return null
            return (
              <div className="flex items-center gap-1">
                {included ? (
                  <EditButton
                    name={String(row["name"])}
                    onClick={() => {
                      onEdit(id)
                    }}
                  />
                ) : null}
                <CancelCell
                  cancelled={!included}
                  disabled={disabled}
                  onCancel={() => {
                    onCancel(id)
                  }}
                  onUndo={() => {
                    onUndo(id)
                  }}
                />
              </div>
            )
          }}
          rowDetails={false}
          rowNoun={[noun.toLowerCase(), `${noun.toLowerCase()}s`]}
          rows={tableRows}
          searchable={rows.length >= SEARCH_FROM}
        />
      </div>
      {footnote ? <p className="text-muted-foreground text-xs">{footnote}</p> : null}
    </div>
  )
}
