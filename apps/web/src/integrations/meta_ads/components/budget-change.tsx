// apps/web/src/integrations/meta_ads/components/budget-change.tsx

import { CircleAlertIcon, ExternalLinkIcon, PencilIcon } from "lucide-react"
import { useState } from "react"

import type { EditedValue } from "@/components/tool-ui/edited-values"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { DataTable, type DataColumn, type DataRow } from "@/components/ui/data-table"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { ChangeBanner } from "@/integrations/ads/components/change-banner"
import {
  MetaAdsOutcomeTable,
  type MetaAdsOutcomeRow,
} from "@/integrations/meta_ads/components/outcome-table"
import { adsManagerObjectUrl } from "@/integrations/meta_ads/lib/ads-manager-link"
import {
  BUDGET_OBJECT_TITLES,
  budgetKindSuffix,
  budgetMoney,
  budgetNotes,
  budgetRowKey,
  budgetRows,
  dailyTotal,
  DAYS_PER_MONTH,
  editBudgets,
  isBudgetAmount,
  recentChangesNote,
  type BudgetChangeArgs,
  type BudgetChangeResult,
  type BudgetRow,
} from "@/integrations/meta_ads/lib/budget-change"
import { cn } from "@/lib/utils"
import { currencySymbol, formatCurrency, formatPercentageChange, pluralize } from "@/lib/format"

const SEARCH_FROM = 10
const PAGE_SIZE = 25
const INVALID_AMOUNT = "Enter an amount above zero, with at most two decimal places."

const COLUMNS: DataColumn[] = [
  { key: "include", kind: "text", label: "Include", width: 72 },
  { key: "name", kind: "text", label: "Name", width: 240 },
  { key: "now", kind: "text", label: "Now", width: 130 },
  { key: "amount", kind: "text", label: "New Budget", width: 190 },
  { key: "change", kind: "text", label: "Change", width: 90 },
  { key: "check", kind: "text", label: "Check", width: "auto" },
  { key: "link", kind: "text", label: "Ads Manager", width: 110 },
]

type Edit = (key: string, change: { amount: string } | { included: boolean }) => void

// What a row needs fixing or watching, from its amount and server check.
function rowStatus(row: BudgetRow) {
  const { change, included } = row
  const valid = isBudgetAmount(change.amount)
  const problem = included ? (change.check?.problem ?? null) : null
  const recent = included && !problem ? recentChangesNote(change.check) : null
  return { valid, problem, recent, toFix: included && (!valid || problem !== null) }
}

export function BudgetApprovalSummary({
  args,
  disabled,
  onFieldEdit,
  proposed,
}: {
  args: BudgetChangeArgs
  disabled: boolean
  onFieldEdit: (key: string, value: EditedValue) => void
  proposed: BudgetChangeArgs
}) {
  const [onlyProblems, setOnlyProblems] = useState(false)
  const rows = budgetRows(proposed, args)
  const kept = rows.filter((row) => row.included).length
  const total = dailyTotal(rows)
  const statuses = rows.map(rowStatus)
  const toFix = statuses.filter((status) => status.toFix).length
  const mightReject = statuses.filter((status) => !status.toFix && status.recent).length
  // The toggle leaves with the last problem, so the filter can't outlive it.
  const filtered = onlyProblems && toFix + mightReject > 0
  const edit: Edit = (key, change) => {
    onFieldEdit("updates", editBudgets(rows, key, change))
  }
  const byKey = new Map(rows.map((row) => [budgetRowKey(row.change), row]))
  const tableRows: DataRow[] = rows.flatMap((row, index) => {
    const status = statuses[index]
    if (filtered && !status?.toFix && !status?.recent) return []
    const { change } = row
    return [
      {
        key: budgetRowKey(change),
        include: row.included ? "yes" : "no",
        name: change.name,
        now: change.previousAmount ?? "",
        amount: change.amount,
        change: "",
        check: "",
        link: "",
      },
    ]
  })
  return (
    <div className="grid min-w-0 gap-3">
      <ChangeBanner
        detail={`${String(kept)} of ${String(rows.length)} ${pluralize(rows.length, "budget")}`}
      />
      {total ? <BudgetTotalLine total={total} /> : null}
      {toFix + mightReject > 0 ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p
            className={cn(
              "text-sm font-medium",
              toFix > 0 ? "text-destructive" : "text-warning-text"
            )}
          >
            {[
              toFix > 0
                ? `${String(toFix)} ${pluralize(toFix, "budget")} to fix before you can approve`
                : null,
              mightReject > 0 ? `${String(mightReject)} might be rejected by Meta` : null,
            ]
              .filter(Boolean)
              .join(" · ")}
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
      <div aria-label="Proposed budget changes" role="group">
        <DataTable
          columns={COLUMNS}
          pageSize={PAGE_SIZE}
          renderCell={(column, values) => {
            const row = byKey.get(String(values["key"]))
            if (!row) return null
            return <BudgetCell column={column.key} disabled={disabled} edit={edit} row={row} />
          }}
          rowClassName={(values) => (values["include"] === "no" ? "opacity-60" : undefined)}
          rowDetails={false}
          rowNoun={["budget", "budgets"]}
          rows={tableRows}
          searchable={rows.length >= SEARCH_FROM}
        />
      </div>
      <p className="text-muted-foreground text-sm">Untick a row to leave that budget as it is.</p>
    </div>
  )
}

/** One sentence on what the kept daily budgets add up to, with no headline figure. */
function BudgetTotalLine({ total }: { total: NonNullable<ReturnType<typeof dailyTotal>> }) {
  const percent = formatPercentageChange(total.before, total.after)
  const month = formatCurrency(total.after * DAYS_PER_MONTH, total.currency, {
    maximumFractionDigits: 0,
  })
  return (
    <p className="text-sm">
      Daily budgets go from{" "}
      <strong className="font-semibold tabular-nums">
        {formatCurrency(total.before, total.currency)} to{" "}
        {formatCurrency(total.after, total.currency)}
      </strong>{" "}
      a day in total
      {percent === "—" ? null : (
        <>
          {" "}
          <Badge variant={total.after < total.before ? "secondary" : "success"}>{percent}</Badge>
        </>
      )}
      , about {month} a month.
    </p>
  )
}

function BudgetCell({
  column,
  disabled,
  edit,
  row,
}: {
  column: string
  disabled: boolean
  edit: Edit
  row: BudgetRow
}) {
  const { change, included } = row
  const key = budgetRowKey(change)
  const { valid, problem, recent } = rowStatus(row)
  const previous = change.previousAmount === null ? null : Number(change.previousAmount)
  if (column === "include")
    return (
      <Checkbox
        aria-label={`Include ${change.name}`}
        checked={included}
        disabled={disabled}
        onCheckedChange={(checked) => {
          edit(key, { included: checked })
        }}
      />
    )
  if (column === "name")
    return (
      <div className="grid min-w-0 gap-0.5 whitespace-normal">
        <span className="font-medium wrap-anywhere">{change.name}</span>
        <span className="text-muted-foreground text-xs wrap-anywhere">
          {[BUDGET_OBJECT_TITLES[change.type], change.kind, change.scope]
            .filter(Boolean)
            .join(" · ")}
        </span>
      </div>
    )
  if (column === "now")
    return (
      <span className="text-muted-foreground tabular-nums">
        {change.previousAmount === null
          ? "—"
          : `${budgetMoney(change.previousAmount, change.currency)} ${budgetKindSuffix(change.kind)}`}
      </span>
    )
  if (column === "amount") {
    // The first note sits under the amount; the recent-changes warning goes in Check.
    const note = budgetNotes(change).find((text) => text !== recent)
    return (
      <div className="grid min-w-0 gap-1 whitespace-normal">
        <AmountEditor
          disabled={disabled || !included}
          edit={edit}
          invalid={included && !valid}
          row={row}
        />
        {included && note ? <span className="text-muted-foreground text-xs">{note}</span> : null}
      </div>
    )
  }
  if (column === "change") {
    const percent =
      previous !== null && valid ? formatPercentageChange(previous, Number(change.amount)) : "—"
    return included && percent !== "—" ? (
      <Badge variant={Number(change.amount) < (previous ?? 0) ? "secondary" : "success"}>
        {percent}
      </Badge>
    ) : null
  }
  if (column === "check") {
    if (!included) return <span className="text-muted-foreground">Left as it is</span>
    const rest = budgetNotes(change)
      .filter((text) => text !== recent)
      .slice(1)
    const warnings = [...rest, ...(recent ? [recent] : [])]
    if (!valid) return <span className="text-destructive whitespace-normal">{INVALID_AMOUNT}</span>
    if (problem)
      return (
        <span className="text-destructive flex items-start gap-2 font-medium whitespace-normal">
          <CircleAlertIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          {problem}
        </span>
      )
    if (warnings.length > 0)
      return (
        <span className="text-warning-text grid gap-1 whitespace-normal">
          {warnings.map((text) => (
            <span key={text}>{text}</span>
          ))}
        </span>
      )
    return <Badge variant="success">Ready</Badge>
  }
  const href = adsManagerObjectUrl(change.type, change.accountId, change.id)
  return href ? (
    <a
      aria-label={`Open ${change.name} in Ads Manager`}
      className="text-primary hover:bg-muted inline-flex size-7 items-center justify-center rounded-md"
      href={href}
      rel="noreferrer"
      target="_blank"
    >
      <ExternalLinkIcon aria-hidden="true" className="size-4" />
    </a>
  ) : null
}

/** The new amount as a one-line button; the amount itself is edited in a popover. */
function AmountEditor({
  disabled,
  edit,
  invalid,
  row,
}: {
  disabled: boolean
  edit: Edit
  invalid: boolean
  row: BudgetRow
}) {
  const [open, setOpen] = useState(false)
  const { change } = row
  const key = budgetRowKey(change)
  const symbol = change.currency ? currencySymbol(change.currency) : null
  const label = change.kind === "lifetime" ? "New Lifetime Budget" : "New Daily Budget"
  const inputId = `budget-amount-${key}`
  const month =
    change.kind === "daily" && change.currency && !invalid
      ? ` · about ${formatCurrency(Number(change.amount) * DAYS_PER_MONTH, change.currency, { maximumFractionDigits: 0 })} a month after`
      : ""
  return (
    <Popover onOpenChange={setOpen} open={open}>
      <PopoverTrigger
        render={
          <Button
            aria-invalid={invalid}
            aria-label={`Edit the new budget for ${change.name}`}
            className="aria-invalid:border-destructive w-fit justify-between gap-2 tabular-nums"
            disabled={disabled}
            size="sm"
            type="button"
            variant="outline"
          />
        }
      >
        <span>
          {symbol}
          {change.amount} {budgetKindSuffix(change.kind)}
        </span>
        <PencilIcon className="text-muted-foreground shrink-0" />
      </PopoverTrigger>
      <PopoverContent align="start" className="w-[min(20rem,calc(100vw-2rem))] gap-3">
        <div className="grid gap-1.5">
          <Label htmlFor={inputId}>{label}</Label>
          <div className="flex items-center gap-1.5 tabular-nums">
            {symbol ? <span className="text-muted-foreground text-sm">{symbol}</span> : null}
            <Input
              aria-invalid={invalid}
              id={inputId}
              inputMode="decimal"
              onChange={(event) => {
                edit(key, { amount: event.currentTarget.value })
              }}
              value={change.amount}
            />
            <span className="text-muted-foreground text-sm whitespace-nowrap">
              {budgetKindSuffix(change.kind)}
            </span>
          </div>
          {invalid ? <p className="text-destructive text-xs">{INVALID_AMOUNT}</p> : null}
        </div>
        {change.previousAmount !== null ? (
          <p className="text-muted-foreground text-xs">
            Now {budgetMoney(change.previousAmount, change.currency)}{" "}
            {budgetKindSuffix(change.kind)}
            {month}
          </p>
        ) : null}
        <Button
          className="w-fit"
          onClick={() => {
            setOpen(false)
          }}
          size="sm"
          type="button"
        >
          Done
        </Button>
      </PopoverContent>
    </Popover>
  )
}

export function BudgetOutcome({ result }: { result: BudgetChangeResult }) {
  const money = (amount: string | null) => (amount ? budgetMoney(amount, result.currency) : "—")
  const rows: MetaAdsOutcomeRow[] = result.budgets.map((row) => {
    const applied = row.outcome === "failed" ? null : row.amount
    return {
      name: row.name,
      before: money(row.previousAmount),
      after: money(applied),
      change: applied ? formatPercentageChange(Number(row.previousAmount), Number(applied)) : "—",
      outcome: row.outcome,
      details: row.message ?? "",
      errorCode: row.errorCode,
    }
  })
  return (
    <MetaAdsOutcomeTable
      columns={[
        { key: "name", kind: "text", label: "Name" },
        { key: "before", kind: "text", label: "Before", align: "right" },
        { key: "after", kind: "text", label: "After", align: "right" },
        { key: "change", kind: "text", label: "Change", align: "right" },
      ]}
      exportFilename="meta-ads-budgets.csv"
      rows={rows}
    />
  )
}
