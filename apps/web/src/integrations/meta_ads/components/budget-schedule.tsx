// apps/web/src/integrations/meta_ads/components/budget-schedule.tsx

import { CircleAlertIcon } from "lucide-react"
import { useState } from "react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Popover,
  PopoverContent,
  PopoverDescription,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from "@/components/ui/popover"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import type { EditedValue } from "@/components/tool-ui/edited-values"
import { MoneyField } from "@/integrations/ads/components/money-field"
import { SelectField, TextField } from "@/integrations/ads/components/controls"
import { ChangeBanner } from "@/integrations/ads/components/change-banner"
import { EditButton } from "@/integrations/ads/components/edit-button"
import {
  MetaAdsLink,
  MetaAdsOutcomeTable,
  type MetaAdsOutcomeRow,
} from "@/integrations/meta_ads/components/outcome-table"
import { adsManagerObjectUrl } from "@/integrations/meta_ads/lib/ads-manager-link"
import { budgetMoney } from "@/integrations/meta_ads/lib/budget-change"
import {
  SCHEDULE_OBJECT_TITLES,
  editPeriods,
  existingIncrease,
  formatLocalTime,
  highestBudget,
  periodIncrease,
  periodProblems,
  periodRows,
  scheduleTimeline,
  type BudgetPeriod,
  type BudgetScheduleArgs,
  type BudgetScheduleResult,
  type PeriodRow as Row,
  type ScheduleCheck,
  type ScheduleTimeline,
} from "@/integrations/meta_ads/lib/budget-schedule"
import { pluralize } from "@/lib/format"
import { cn } from "@/lib/utils"

type Edit = (index: number, change: Partial<BudgetPeriod> | { included: boolean }) => void

const INCREASE_KINDS = [
  { value: "amount", label: "Fixed Amount" },
  { value: "percent", label: "Percentage" },
] as const

const BAR_TONES = {
  existing: "bg-muted-foreground/50",
  new: "bg-primary",
  // A diagonal hatch over the red, so a blocked period reads without colour.
  blocked:
    "bg-destructive bg-[repeating-linear-gradient(135deg,transparent_0_4px,rgb(255_255_255/0.35)_4px_8px)]",
} as const

export function BudgetScheduleApproval({
  args,
  disabled,
  onFieldEdit,
  proposed,
}: {
  args: BudgetScheduleArgs
  disabled: boolean
  onFieldEdit: (key: string, value: EditedValue) => void
  proposed: BudgetScheduleArgs
}) {
  const check = args.check
  const currency = check?.currency ?? null
  const rows = periodRows(proposed, args)
  const problems = periodProblems(args)
  const highest = highestBudget(args)
  const numbers = rows.flatMap((row, index) => (row.included ? [index + 1] : []))
  const timeline = scheduleTimeline(args, numbers)
  const href = adsManagerObjectUrl(args.type, args.accountId, args.id)
  const edit: Edit = (index, change) => {
    onFieldEdit("periods", editPeriods(rows, index, change))
  }
  // Each row with its place in `args.periods` while it is switched on.
  const lines = rows.map((row, index) => ({
    row,
    index,
    problem: row.included ? (problems[numbers.indexOf(index + 1)] ?? null) : null,
  }))
  const listed = lines.flatMap(({ index, problem }) => (problem ? [{ index, problem }] : []))
  const warnings = check?.problems ?? []
  // Nothing can be added to this target, whatever its periods say.
  const blocked = check?.unavailable === true || warnings.length > 0
  return (
    <div className="grid min-w-0 gap-3">
      {blocked || listed.length > 0 ? (
        <div
          className="border-destructive/40 bg-destructive/5 grid gap-1.5 rounded-lg border px-3 py-2.5"
          role="alert"
        >
          {check?.unavailable ? (
            <Problem>
              This budget couldn&apos;t be checked before approval, so it can&apos;t be scheduled.
            </Problem>
          ) : null}
          {warnings.map((problem) => (
            <Problem key={problem}>{problem}</Problem>
          ))}
          {listed.map(({ index, problem }) => (
            <Problem key={index}>
              <strong>Period {index + 1}.</strong> {problem} Change it, or untick it to approve the
              others.
            </Problem>
          ))}
        </div>
      ) : null}
      {blocked ? null : (
        <ChangeBanner
          detail={
            <>
              {args.name} · {SCHEDULE_OBJECT_TITLES[args.type]}
              {check?.dailyBudget ? (
                <>
                  {" · daily budget "}
                  <strong className="text-foreground">
                    {budgetMoney(check.dailyBudget, currency)}
                  </strong>
                  {highest !== null ? (
                    <>
                      , going up to{" "}
                      <strong className="text-foreground">
                        {budgetMoney(highest.toFixed(2), currency)} a day
                      </strong>{" "}
                      during {args.periods.length} new {pluralize(args.periods.length, "period")}.
                      After each period it goes back to {budgetMoney(check.dailyBudget, currency)}.
                    </>
                  ) : (
                    "."
                  )}
                </>
              ) : (
                "."
              )}
            </>
          }
          title="Spend goes up during these periods"
        />
      )}
      {timeline && !blocked ? <Timeline timeline={timeline} /> : null}
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead className="w-8">
              <span className="sr-only">Add</span>
            </TableHead>
            <TableHead>Period</TableHead>
            <TableHead>Starts</TableHead>
            <TableHead>Ends</TableHead>
            <TableHead>Increase</TableHead>
            <TableHead>Check</TableHead>
            <TableHead>
              <span className="sr-only">Edit</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {lines.map(({ row, index, problem }) => (
            <PeriodTableRow
              // Periods have no ID until Meta adds them, and a key from their values would remount the row on each edit.
              key={index}
              blocked={blocked}
              check={check}
              disabled={disabled}
              edit={edit}
              index={index}
              problem={problem}
              row={row}
            />
          ))}
          {check?.existing.map((period) => {
            const { increase, budget } = existingIncrease(period, check)
            return (
              <TableRow key={`${period.start}-${period.end}`} className="text-muted-foreground">
                <TableCell />
                <TableCell>Existing</TableCell>
                <TableCell>{formatLocalTime(period.start)}</TableCell>
                <TableCell>{formatLocalTime(period.end)}</TableCell>
                <TableCell>
                  {increase}
                  {budget ? <span className="block text-xs">{budget}</span> : null}
                </TableCell>
                <TableCell>Already Scheduled</TableCell>
                <TableCell />
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-muted-foreground text-sm">
          {check?.timeZone ? `Times are in ${check.timeZone}.` : ""}
        </p>
        {href ? <MetaAdsLink href={href}>Open in Ads Manager</MetaAdsLink> : null}
      </div>
    </div>
  )
}

function Problem({ children }: { children: React.ReactNode }) {
  return (
    <p className="text-destructive flex items-start gap-2 text-sm">
      <CircleAlertIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
      <span>{children}</span>
    </p>
  )
}

function PeriodTableRow({
  blocked,
  check,
  disabled,
  edit,
  index,
  problem,
  row,
}: {
  blocked: boolean
  check: ScheduleCheck | null
  disabled: boolean
  edit: Edit
  index: number
  problem: string | null
  row: Row
}) {
  const [open, setOpen] = useState(false)
  const { period, included } = row
  const currency = check?.currency ?? null
  const percent = period.increasePercent !== null
  const number = index + 1
  const { increase, budget } = periodIncrease(period, check)
  return (
    <TableRow className={cn(!included && "text-muted-foreground")}>
      <TableCell>
        <Checkbox
          aria-label={`Add Period ${String(number)}`}
          checked={included}
          disabled={disabled}
          onCheckedChange={(checked) => {
            edit(index, { included: checked })
          }}
        />
      </TableCell>
      <TableCell className="font-medium">Period {number}</TableCell>
      <TableCell>{formatLocalTime(period.start)}</TableCell>
      <TableCell>{formatLocalTime(period.end)}</TableCell>
      <TableCell>
        {increase}
        {budget ? <span className="text-muted-foreground block text-xs">{budget}</span> : null}
      </TableCell>
      <TableCell>
        {!included ? (
          "Left out"
        ) : blocked || problem ? (
          <Badge variant="destructive">{"Can't Be Added"}</Badge>
        ) : (
          <Badge variant="success">Ready</Badge>
        )}
      </TableCell>
      <TableCell>
        {included && !disabled && !blocked ? (
          <Popover open={open} onOpenChange={setOpen}>
            <PopoverTrigger render={<span className="inline-flex" />}>
              <EditButton
                name={`Period ${String(number)}`}
                onClick={() => {
                  setOpen((was) => !was)
                }}
              />
            </PopoverTrigger>
            <PopoverContent align="end" className="w-[min(26rem,calc(100vw-2rem))] gap-3">
              <PopoverHeader>
                <PopoverTitle>Period {number}</PopoverTitle>
                <PopoverDescription>
                  Times are in {check?.timeZone ?? "the account's time zone"}.
                </PopoverDescription>
              </PopoverHeader>
              <div className="grid min-w-0 gap-3 sm:grid-cols-2">
                <TextField
                  disabled={disabled}
                  label="Starts"
                  onChange={(start) => {
                    edit(index, { start })
                  }}
                  type="datetime-local"
                  value={period.start}
                />
                <TextField
                  disabled={disabled}
                  label="Ends"
                  onChange={(end) => {
                    edit(index, { end })
                  }}
                  type="datetime-local"
                  value={period.end}
                />
                <SelectField
                  disabled={disabled}
                  label="Increase By"
                  onChange={(kind) => {
                    edit(
                      index,
                      kind === "percent"
                        ? { increaseAmount: null, increasePercent: period.increasePercent ?? "50" }
                        : { increaseAmount: period.increaseAmount ?? "", increasePercent: null }
                    )
                  }}
                  options={INCREASE_KINDS}
                  value={percent ? "percent" : "amount"}
                />
                <MoneyField
                  currency={percent ? null : currency}
                  disabled={disabled}
                  invalid={problem !== null}
                  label="Increase"
                  onChange={(value) => {
                    edit(index, percent ? { increasePercent: value } : { increaseAmount: value })
                  }}
                  suffix={percent ? "%" : undefined}
                  value={(percent ? period.increasePercent : period.increaseAmount) ?? ""}
                />
              </div>
              {problem ? <p className="text-destructive text-sm font-medium">{problem}</p> : null}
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
        ) : null}
      </TableCell>
    </TableRow>
  )
}

/** Existing and new periods on one strip across the dates they span. */
function Timeline({ timeline }: { timeline: ScheduleTimeline }) {
  const count = (tone: keyof typeof BAR_TONES) =>
    timeline.bars.filter((bar) => bar.tone === tone).length
  return (
    <div className="grid min-w-0 gap-1">
      <div
        aria-label={`Timeline from ${timeline.from} to ${timeline.to}: ${String(count("new"))} new, ${String(count("existing"))} already scheduled, ${String(count("blocked"))} that can't be added`}
        className="bg-muted relative h-7 rounded-md"
        role="img"
      >
        {timeline.bars.map((bar) => (
          <span
            key={`${bar.label}-${String(bar.left)}-${String(bar.width)}`}
            className={cn(
              "absolute inset-y-0 min-w-0.5 overflow-hidden rounded-md px-1.5 text-xs leading-7 text-ellipsis whitespace-nowrap",
              bar.tone === "existing" ? "text-foreground" : "text-white",
              BAR_TONES[bar.tone]
            )}
            style={{ left: `${String(bar.left)}%`, width: `${String(bar.width)}%` }}
          >
            {bar.label}
          </span>
        ))}
      </div>
      <div className="text-muted-foreground flex justify-between text-xs">
        <span>{timeline.from}</span>
        <span>{timeline.to}</span>
      </div>
      <div className="text-muted-foreground flex flex-wrap gap-x-3 gap-y-1 text-xs">
        <Legend tone="new">New</Legend>
        <Legend tone="existing">Already Scheduled</Legend>
        <Legend tone="blocked">Can&apos;t Be Added</Legend>
      </div>
    </div>
  )
}

function Legend({ children, tone }: { children: string; tone: keyof typeof BAR_TONES }) {
  return (
    <span className="flex items-center gap-1.5">
      <span aria-hidden="true" className={cn("size-2.5 rounded-xs", BAR_TONES[tone])} />
      {children}
    </span>
  )
}

export function BudgetScheduleOutcome({ result }: { result: BudgetScheduleResult }) {
  const rows: MetaAdsOutcomeRow[] = result.periods.map((period) => ({
    starts: formatLocalTime(period.start),
    ends: formatLocalTime(period.end),
    increase:
      `+${budgetMoney(period.increaseAmount, result.currency)}` +
      (period.increasePercent !== null ? ` (${String(period.increasePercent)}%)` : ""),
    outcome: period.outcome,
    details: period.message ?? "",
    errorCode: period.errorCode,
  }))
  return (
    <div className="grid min-w-0 gap-2">
      <p className="text-muted-foreground text-sm">
        {result.name}: daily budget {budgetMoney(result.dailyBudget, result.currency)}. Times are in{" "}
        {result.timeZone}.
      </p>
      <MetaAdsOutcomeTable
        columns={[
          { key: "starts", kind: "text", label: "Starts" },
          { key: "ends", kind: "text", label: "Ends" },
          { key: "increase", kind: "text", label: "Increase", align: "right" },
        ]}
        exportFilename="meta-ads-budget-increases.csv"
        rows={rows}
      />
    </div>
  )
}
