// apps/web/src/integrations/meta_ads/components/launch-ad-set-table.tsx

import { useMemo } from "react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { DataTable, type DataColumn, type DataRow } from "@/components/ui/data-table"
import { adSetSummaries } from "@/integrations/meta_ads/lib/create-ad-set"
import type { AdRow } from "@/integrations/meta_ads/lib/create-ads-checks"
import { adSetProblem, type LaunchArgs } from "@/integrations/meta_ads/lib/launch-model"
import { targetingSentences } from "@/integrations/meta_ads/lib/targeting-sentence"
import { pluralize } from "@/lib/format"
import { SELECTED_ROW_CLASS } from "@/integrations/ads/lib/selected-row"

// Below this many ad sets the table's search only adds noise.
const SEARCH_FROM = 10
const COLUMNS: DataColumn[] = [
  { key: "name", kind: "text", label: "Ad Set", width: 200 },
  { key: "who", kind: "text", label: "Who Sees It", width: 260 },
  { key: "budget", kind: "text", label: "Budget" },
  { key: "ads", kind: "number", label: "Ads" },
  { key: "check", kind: "text", label: "Check" },
  { key: "edit", kind: "text", label: "Settings" },
]

/** The launch's ad sets; a click shows only its ads below, and Edit opens its settings. */
export function LaunchAdSetTable({
  args,
  onEdit,
  onSelect,
  onlyProblems,
  rows,
  selected,
}: {
  args: LaunchArgs
  onEdit: (key: string) => void
  onSelect: (key: string | null) => void
  onlyProblems: boolean
  rows: readonly AdRow[]
  selected: string | null
}) {
  const tableRows = useMemo<DataRow[]>(
    () =>
      args.adSets.flatMap(({ key, args: adSet }) => {
        const ads = rows.filter((row) => row.ad.adSetIds.includes(key))
        const failing = ads.filter((row) => row.check === "error").length
        const problem =
          adSetProblem(args, key) ??
          (failing > 0 ? `${String(failing)} ${pluralize(failing, "ad")} to fix` : null)
        if (onlyProblems && !problem) return []
        return [
          {
            key,
            name: adSet.name || "Unnamed ad set",
            who:
              targetingSentences(adSet.targeting, {
                specialCategory: adSet.specialCategory,
              })[0] ?? "",
            budget: adSetSummaries(adSet).budget,
            ads: ads.length,
            check: problem ?? "Ready",
            problem: problem ? "yes" : "no",
            edit: "",
          },
        ]
      }),
    [args, onlyProblems, rows]
  )
  return (
    <DataTable
      columns={COLUMNS}
      onRowClick={(row) => {
        const key = String(row["key"])
        onSelect(key === selected ? null : key)
      }}
      pageSize={25}
      renderCell={(column, row) => {
        if (column.key === "name")
          return <span className="font-medium wrap-anywhere">{String(row["name"])}</span>
        if (column.key === "who")
          return <span className="block text-sm whitespace-normal">{String(row["who"])}</span>
        if (column.key === "check")
          return row["problem"] === "yes" ? (
            <span className="text-destructive block text-sm whitespace-normal">
              {String(row["check"])}
            </span>
          ) : (
            <Badge variant="success">Ready</Badge>
          )
        if (column.key !== "edit") return null
        return (
          <Button
            aria-label={`Edit ${String(row["name"])}`}
            onClick={(event) => {
              // The row selects the ad set's ads on click; editing shouldn't.
              event.stopPropagation()
              onEdit(String(row["key"]))
            }}
            size="sm"
            type="button"
            variant="ghost"
          >
            Edit
          </Button>
        )
      }}
      rowClassName={(row) => (row["key"] === selected ? SELECTED_ROW_CLASS : undefined)}
      rowDetails={false}
      rowNoun={["ad set", "ad sets"]}
      rows={tableRows}
      searchable={args.adSets.length >= SEARCH_FROM}
    />
  )
}
