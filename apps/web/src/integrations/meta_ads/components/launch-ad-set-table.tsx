// apps/web/src/integrations/meta_ads/components/launch-ad-set-table.tsx

import { useMemo } from "react"

import { Badge } from "@/components/ui/badge"
import { EditButton } from "@/integrations/ads/components/edit-button"
import { DataTable, type DataColumn, type DataRow } from "@/components/ui/data-table"
import { adSetSummaries } from "@/integrations/meta_ads/lib/create-ad-set"
import type { AdRow } from "@/integrations/meta_ads/lib/create-ads-checks"
import { adSetProblem, type LaunchArgs } from "@/integrations/meta_ads/lib/launch-model"
import { targetingSentences } from "@/integrations/meta_ads/lib/targeting-sentence"
import { pluralize } from "@/lib/format"
import { SELECTED_ROW_CLASS } from "@/integrations/ads/lib/selected-row"

// Below this many ad sets the table's search only adds noise.
const SEARCH_FROM = 10
const BUDGET: DataColumn = { key: "budget", kind: "text", label: "Budget", width: 160 }
const COLUMNS: DataColumn[] = [
  { key: "name", kind: "text", label: "Ad Set", width: 180 },
  { key: "who", kind: "text", label: "Who Sees It", width: "auto" },
  { key: "ads", kind: "number", label: "Ads", width: 72 },
  { key: "check", kind: "text", label: "Check", width: 128 },
  { key: "edit", kind: "text", label: "Settings", width: 96 },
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
      // A campaign budget is the same on every row, so the campaign line shows it instead.
      columns={
        args.campaign.budget.mode === "ad_set"
          ? [...COLUMNS.slice(0, 2), BUDGET, ...COLUMNS.slice(2)]
          : COLUMNS
      }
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
          <EditButton
            name={String(row["name"])}
            onClick={() => {
              onEdit(String(row["key"]))
            }}
          />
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
