// apps/web/src/integrations/google_ads/components/update-budgets-approval.tsx

import { ArrowRightIcon, PencilIcon } from "lucide-react"
import { useMemo, useState } from "react"

import type { ToolApprovalDecisionControls } from "@/components/tool-ui/approval-types"
import type { EditedValue } from "@/components/tool-ui/edited-values"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  DataTable,
  type DataColumn,
  type DataRow,
  type DataTableTab,
} from "@/components/ui/data-table"
import {
  Popover,
  PopoverContent,
  PopoverDescription,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from "@/components/ui/popover"
import { AttentionLine } from "@/integrations/ads/components/attention-line"
import { CancelCell } from "@/integrations/ads/components/cancel-cell"
import { ChangeBanner } from "@/integrations/ads/components/change-banner"
import { ChangeSummary } from "@/integrations/ads/components/change-summary"
import { CommittedInput } from "@/integrations/ads/components/committed-input"
import { SegmentedChoice } from "@/integrations/ads/components/controls"
import { EntitySearch } from "@/integrations/ads/components/entity-search"
import { ParentTable } from "@/integrations/ads/components/parent-table"
import { PercentInput } from "@/integrations/ads/components/percent-input"
import { CheckChanges } from "@/integrations/google_ads/components/check-changes"
import { moneyInput, scaledMoney } from "@/integrations/google_ads/lib/campaign-bidding"
import { parseGoogleAdsMoney } from "@/integrations/google_ads/lib/field-values"
import {
  budgetCounts,
  budgetCurrency,
  budgetKindText,
  budgetParents,
  budgetRows,
  budgetsBannerDetail,
  budgetsNeedCheck,
  cancelledBudgetChanges,
  dailyDelta,
  DAYS_PER_MONTH,
  DELIVERIES,
  DELIVERY_LABELS,
  editedBudgetChanges,
  monthAtAmount,
  moneyText,
  NETWORK_LABELS,
  networkOrderText,
  networkTier,
  parseCancelledBudgetChanges,
  requestedNetworkOrder,
  totalDailyDelta,
  withAmount,
  withDelivery,
  withNetworkCap,
  withNetworkPriority,
  withNetworkTier,
  withSharedBudget,
  type BudgetRow,
  type CancelledBudgetChange,
  type Network,
  type NetworkPriority,
  type NetworkTier,
  type UpdateBudgetsArgs,
} from "@/integrations/google_ads/lib/update-budgets"
import { currencySymbol, formatCurrency, formatPercentageChange } from "@/lib/format"
import { isRecord } from "@/lib/guards"

const TOOL_NAME = "google_ads_update_budgets"
// Below this many changes the summary and the table tools only add noise.
const TOOLS_FROM = 10

const COLUMNS: DataColumn[] = [
  { key: "name", kind: "text", label: "Campaign or Budget", width: 220 },
  { key: "budget", kind: "text", label: "Budget", width: 170 },
  { key: "amount", kind: "text", label: "Daily Amount", width: 230 },
  { key: "change", kind: "text", label: "Change", width: 90 },
  { key: "spend", kind: "text", label: "Spent This Month", width: 130 },
  { key: "month", kind: "text", label: "Month at New Amount", width: 150 },
  { key: "monthly", kind: "text", label: "Est. Monthly", width: 120 },
  { key: "cancel", kind: "text", label: "Cancel", width: 80 },
]

const PARENT_COLUMNS: DataColumn[] = [
  { key: "budget", kind: "text", label: "Budget", width: 220 },
  { key: "problems", kind: "text", label: "Problems", width: 130 },
]

const DELIVERY_OPTIONS = DELIVERIES.map((value) => ({ value, label: DELIVERY_LABELS[value] }))
// Google's own sites come first in the editor, as most budgets put them.
const EDITOR_NETWORKS: readonly Network[] = [
  "OWNED_AND_OPERATED",
  "SEARCH_PARTNER",
  "GOOGLE_DISPLAY",
]
const TIER_OPTIONS: { value: NetworkTier; label: string }[] = [
  { value: "first", label: "First" },
  { value: "then", label: "After" },
  { value: "off", label: "Not Used" },
]

type Ids = Iterable<string>

export function UpdateBudgetsApproval({
  args,
  checked,
  controls,
  disabled,
  onFieldEdit,
}: {
  args: UpdateBudgetsArgs
  // The request Google last answered for.
  checked: UpdateBudgetsArgs
  controls: ToolApprovalDecisionControls
  disabled: boolean
  onFieldEdit: (key: string, value: EditedValue) => void
}) {
  const [tab, setTab] = useState("all")
  const [selected, setSelected] = useState<ReadonlySet<string>>(() => new Set())
  const cancelled = useMemo(
    () => parseCancelledBudgetChanges(controls.retained),
    [controls.retained]
  )
  const rows = useMemo(() => budgetRows(args, checked, cancelled), [args, checked, cancelled])
  const byId = useMemo(() => new Map(rows.map((row) => [row.id, row])), [rows])
  const counts = budgetCounts(rows)
  const tools = rows.length >= TOOLS_FROM
  const live = rows.filter((row) => !row.cancelled)
  const accountIds = [...new Set(live.map((row) => row.customerId))]
  const currencies = new Set(accountIds.map((id) => args.accounts.get(id)?.currencyCode ?? null))
  const [currency = null] = currencies
  const [parent, setParent] = useState<string | null>(null)
  const parents = budgetParents(rows, args.accounts, accountIds.length > 1)
  const shown = parent === null ? rows : rows.filter((row) => row.id === parent)

  // A review redraws the card, so cancelled changes live beside the request for Undo.
  const save = (
    changes: Record<string, unknown>[],
    nextCancelled: readonly CancelledBudgetChange[]
  ) => {
    if (nextCancelled !== cancelled) controls.onRetain?.(nextCancelled)
    onFieldEdit("changes", changes)
  }
  const setAmounts = (ids: Ids, amount: (row: BudgetRow) => string | null) => {
    save(
      editedBudgetChanges(args, new Set(ids), (change) => {
        const value = byId.get(change.key)
        const next = value ? amount(value) : null
        return next ? withAmount(change, next) : change.entry
      }),
      cancelled
    )
  }
  const scaleBy = (ids: Ids, percent: number) => {
    setAmounts(ids, (row) => {
      const was = row.was?.amount
      return was ? scaledMoney(was, percent, budgetCurrency(args, row)) : null
    })
  }
  const cancel = (ids: Ids) => {
    const { cancelled: items, changes } = cancelledBudgetChanges(args, new Set(ids))
    save(changes, [...cancelled, ...items])
  }
  const undo = (key: string) => {
    const item = cancelled.find((entry) => entry.key === key)
    if (item)
      save(
        [...args.changes.map((change) => change.entry), item.entry],
        cancelled.filter((entry) => entry !== item)
      )
  }
  // A tab's rows can sit under another parent, so choosing one shows every parent.
  const showTab = (id: string) => {
    setParent(null)
    setTab(id)
  }
  const liveIds = (match: (row: BudgetRow) => boolean) => live.filter(match).map((row) => row.id)
  const raised = liveIds((row) => (dailyDelta(row) ?? 0) > 0)
  const attention = liveIds((row) => row.problem !== null)
  const daily = totalDailyDelta(rows)

  return (
    <div className="grid min-w-0 gap-3">
      <ChangeBanner
        aside={
          // Amounts in different currencies have no meaningful total.
          daily !== 0 && currencies.size === 1 ? (
            <div className="grid text-right">
              <p className="text-sm font-medium tabular-nums">
                {signedMoney(daily, currency)} a day
              </p>
              <p className="text-muted-foreground text-xs tabular-nums">
                about {signedMoney(daily * DAYS_PER_MONTH, currency, 0)} a month
              </p>
            </div>
          ) : null
        }
        detail={budgetsBannerDetail(counts, accountIds, args.accounts)}
      />
      {tools ? (
        <>
          <ChangeSummary
            lines={[
              {
                action: (
                  <PercentInput
                    disabled={disabled}
                    label="Raise every budget in this line by a percentage"
                    onCommit={(percent) => {
                      scaleBy(raised, percent)
                    }}
                  />
                ),
                count: counts.increases,
                id: "raise",
                label: "Raise Daily Budget",
                onSelect: () => {
                  showTab("raise")
                },
                selected: tab === "raise",
              },
              {
                count: counts.decreases,
                id: "lower",
                label: "Lower Daily Budget",
                onSelect: () => {
                  showTab("lower")
                },
                selected: tab === "lower",
              },
              {
                count: counts.shared,
                detail: "every campaign on it changes",
                id: "shared",
                label: "Change a Shared Budget",
                onSelect: () => {
                  showTab("shared")
                },
                selected: tab === "shared",
              },
              {
                count: counts.moves,
                id: "move",
                label: "Move Onto a Shared Budget",
                onSelect: () => {
                  showTab("move")
                },
                selected: tab === "move",
              },
              {
                action: (
                  <Button
                    disabled={disabled}
                    onClick={() => {
                      cancel(attention)
                    }}
                    size="sm"
                    type="button"
                    variant="outline"
                  >
                    Cancel These {String(counts.problems)}
                  </Button>
                ),
                count: counts.problems,
                id: "attention",
                label: "Needs Attention",
                onSelect: () => {
                  showTab("attention")
                },
                selected: tab === "attention",
                tone: "danger",
              },
            ]}
          />
          <AttentionLine
            count={counts.problems}
            onShow={() => {
              showTab("attention")
            }}
          />
        </>
      ) : null}
      {parents.length > 1 ? (
        <ParentTable
          columns={PARENT_COLUMNS}
          disabled={disabled}
          label="Campaigns"
          onCancel={(key) => {
            cancel([key])
          }}
          onSelect={setParent}
          onUndo={undo}
          rowNoun={["campaign or budget", "campaigns and budgets"]}
          rows={parents}
          selected={parent}
        />
      ) : null}
      <DataTable
        activeTab={tab}
        columns={COLUMNS}
        exportFilename="google-ads-budget-changes.csv"
        onTabChange={setTab}
        pageSize={25}
        renderCell={(column, dataRow) => {
          const row = byId.get(String(dataRow["id"]))
          if (!row) return null
          const rowCurrency = budgetCurrency(args, row)
          if (column.key === "name") return <NameCell row={row} />
          if (column.key === "budget")
            return (
              <BudgetCell
                disabled={disabled}
                onChoose={(reference) => {
                  save(
                    editedBudgetChanges(args, new Set([row.id]), (change) =>
                      withSharedBudget(change, reference)
                    ),
                    cancelled
                  )
                }}
                row={row}
              />
            )
          if (column.key === "amount")
            return (
              <AmountCell
                currency={rowCurrency}
                disabled={disabled}
                onAmount={(amount) => {
                  setAmounts([row.id], () => amount)
                }}
                onDelivery={(value) => {
                  save(
                    editedBudgetChanges(args, new Set([row.id]), (change) =>
                      withDelivery(change, value)
                    ),
                    cancelled
                  )
                }}
                onNetworks={(value) => {
                  save(
                    editedBudgetChanges(args, new Set([row.id]), (change) =>
                      withNetworkPriority(change, value)
                    ),
                    cancelled
                  )
                }}
                row={row}
              />
            )
          if (column.key === "change") return <ChangeBadge row={row} />
          if (column.key === "cancel")
            return (
              <CancelCell
                cancelled={row.cancelled}
                disabled={disabled}
                onCancel={() => {
                  cancel([row.id])
                }}
                onUndo={() => {
                  undo(row.key)
                }}
              />
            )
          return null
        }}
        rowClassName={(dataRow) =>
          byId.get(String(dataRow["id"]))?.cancelled ? "opacity-60" : undefined
        }
        rowDetails={false}
        rowNoun={["budget", "budgets"]}
        rows={shown.map((row) => tableRow(row, budgetCurrency(args, row)))}
        {...(tools
          ? {
              searchable: true,
              selection: {
                actions: (
                  <>
                    <CommittedInput
                      ariaLabel="Set the daily amount of every selected budget"
                      className="h-7 w-28 text-sm tabular-nums"
                      disabled={disabled}
                      onCommit={(next) => {
                        const amount = next.trim()
                        if (!parseGoogleAdsMoney(amount)) return false
                        setAmounts(selected, () => amount)
                        return undefined
                      }}
                      placeholder="Set amount"
                      value=""
                    />
                    <PercentInput
                      disabled={disabled}
                      label="Change every selected budget by a percentage"
                      onCommit={(percent) => {
                        scaleBy(selected, percent)
                      }}
                    />
                    <Button
                      disabled={disabled}
                      onClick={() => {
                        cancel(selected)
                        setSelected(new Set())
                      }}
                      size="sm"
                      type="button"
                      variant="ghost"
                    >
                      Cancel These Changes
                    </Button>
                  </>
                ),
                onChange: setSelected,
                rowId: (dataRow: DataRow) => String(dataRow["id"]),
                selected,
              },
              tabs: changeTabs(byId),
            }
          : {})}
      />
      {budgetsNeedCheck(args, checked) && args.changes.length > 0 ? (
        <CheckChanges
          canCheck
          disabled={disabled}
          label={
            [...checked.checks.values()].some((check) => check.unavailable)
              ? "Check Again"
              : "Check Changes"
          }
          note="You changed this request, so Google needs to check it again."
          onCheck={controls.onReview}
          submitting={controls.submitting}
        />
      ) : null}
    </div>
  )
}

function signedMoney(value: number, currency: string | null, digits = 2): string {
  const amount = formatCurrency(Math.abs(value), currency, {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits,
  })
  return `${value < 0 ? "−" : "+"}${amount}`
}

/** The values a row exports and searches by; the cells render their own controls. */
function tableRow(row: BudgetRow, currency: string | null): DataRow {
  // A delivery change keeps the live amount.
  const amount = row.amount ?? row.was?.amount ?? null
  const monthly = amount ? Number(amount) * DAYS_PER_MONTH : null
  return {
    amount: row.sharedBudget
      ? "Shared"
      : `${moneyText(row.was?.amount ?? null, currency)} → ${moneyText(amount, currency)}`,
    budget: row.sharedBudget
      ? `${budgetKindText(row)} → ${row.sharedBudgetLabel ?? "Shared budget"}`
      : budgetKindText(row),
    cancel: "",
    change: changeText(row),
    id: row.id,
    month: row.sharedBudget ? "" : moneyText(monthAtAmount(row, amount), currency),
    monthly: row.sharedBudget ? "Shared" : moneyText(monthly, currency),
    name: row.name,
    spend: moneyText(row.spend, currency),
  }
}

function changeText(row: BudgetRow): string {
  if (row.sharedBudget) return "Move"
  const was = row.was?.amount
  if (row.amount && was) return formatPercentageChange(Number(was), Number(row.amount))
  if (row.delivery) return "Delivery"
  return row.networkPriority ? "Networks" : "—"
}

function changeTabs(byId: ReadonlyMap<string, BudgetRow>): DataTableTab[] {
  const live = (dataRow: DataRow, match: (row: BudgetRow) => boolean) => {
    const row = byId.get(String(dataRow["id"]))
    return row !== undefined && !row.cancelled && match(row)
  }
  const tab = (id: string, label: string, match: (row: BudgetRow) => boolean): DataTableTab => ({
    hideWhenEmpty: true,
    id,
    label,
    match: (dataRow) => live(dataRow, match),
  })
  return [
    { id: "all", label: "All", match: () => true },
    tab("raise", "Raise", (row) => (dailyDelta(row) ?? 0) > 0),
    tab("lower", "Lower", (row) => (dailyDelta(row) ?? 0) < 0),
    tab("shared", "Shared", (row) => row.sharedBudget === null && row.budget?.shared === true),
    tab("move", "Move", (row) => row.sharedBudget !== null),
    tab("attention", "Needs Attention", (row) => row.problem !== null),
  ]
}

/** The name, the problem that blocks it, and every campaign a shared budget funds. */
function NameCell({ row }: { row: BudgetRow }) {
  const funded = row.sharedBudget === null && row.budget?.shared ? row.budget : null
  return (
    <div className="grid min-w-0 gap-0.5 text-sm">
      <span className="font-medium wrap-anywhere whitespace-normal">{row.name}</span>
      {!row.cancelled && row.problem ? (
        <span className="text-destructive text-xs wrap-anywhere whitespace-normal">
          {row.problem}
        </span>
      ) : null}
      {funded && funded.campaigns.length > 0 ? (
        <details className="text-muted-foreground text-xs">
          <summary className="cursor-pointer">
            Funds {String(funded.campaignCount)}{" "}
            {funded.campaignCount === 1 ? "campaign" : "campaigns"}
          </summary>
          <ul className="mt-1 grid gap-0.5">
            {funded.campaigns.map((campaign) => (
              <li key={campaign.name} className="wrap-anywhere whitespace-normal">
                {campaign.name}
              </li>
            ))}
            {funded.campaignCount > funded.campaigns.length ? (
              <li>and {String(funded.campaignCount - funded.campaigns.length)} more</li>
            ) : null}
          </ul>
        </details>
      ) : null}
    </div>
  )
}

/** Own or shared; a move shows where the campaign goes, with a search to choose another. */
function BudgetCell({
  disabled,
  onChoose,
  row,
}: {
  disabled: boolean
  onChoose: (reference: Record<string, unknown>) => void
  row: BudgetRow
}) {
  const [searching, setSearching] = useState(false)
  if (!row.sharedBudget || row.cancelled)
    return <span className="text-sm">{budgetKindText(row)}</span>
  return (
    <div className="grid min-w-0 gap-1 text-sm">
      <span className="flex flex-wrap items-center gap-1">
        <span className="text-muted-foreground">{row.budget?.name ?? "Own"}</span>
        <ArrowRightIcon aria-hidden="true" className="text-muted-foreground size-3.5" />
        <span className="font-medium wrap-anywhere whitespace-normal">
          {row.sharedBudgetLabel ?? "Shared budget"}
        </span>
      </span>
      {row.removesBudget ? (
        <span className="text-muted-foreground text-xs">
          Its own budget is removed, since nothing else uses it.
        </span>
      ) : null}
      {searching ? (
        <EntitySearch
          disabled={disabled}
          entityKind="google_ads_campaign_budget"
          fieldKey="changes"
          label="Search shared budgets"
          onChoose={(choice) => {
            if (isRecord(choice.value)) onChoose(choice.value)
            setSearching(false)
          }}
          toolName={TOOL_NAME}
        />
      ) : (
        <Button
          className="w-fit"
          disabled={disabled}
          onClick={() => {
            setSearching(true)
          }}
          size="xs"
          type="button"
          variant="ghost"
        >
          Choose Another
        </Button>
      )}
    </div>
  )
}

/** The live amount, then the new one as an inline edit, with delivery and networks when they change. */
function AmountCell({
  currency,
  disabled,
  onAmount,
  onDelivery,
  onNetworks,
  row,
}: {
  currency: string | null
  disabled: boolean
  onAmount: (amount: string) => void
  onDelivery: (value: (typeof DELIVERIES)[number]) => void
  onNetworks: (value: NetworkPriority | "account_default") => void
  row: BudgetRow
}) {
  const was = moneyText(row.was?.amount ?? null, currency)
  if (row.sharedBudget) return <span className="text-muted-foreground text-sm">{was} → shared</span>
  if (row.cancelled)
    return (
      <span className="text-muted-foreground text-sm line-through">
        {row.amount !== null || row.networkPriority === null
          ? `${was} → ${moneyText(row.amount, currency)}`
          : `Networks: ${networkOrderText(row.was?.networkPriority ?? null)} → ${networkOrderText(requestedNetworkOrder(row))}`}
      </span>
    )
  const symbol = currency ? currencySymbol(currency) : null
  return (
    <div className="grid gap-1.5">
      {row.amount !== null ? (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted-foreground">{was} →</span>
          <div className="relative flex items-center">
            {symbol ? (
              <span
                aria-hidden="true"
                className="text-muted-foreground pointer-events-none absolute left-2 text-sm"
              >
                {symbol}
              </span>
            ) : null}
            <CommittedInput
              ariaLabel={`New daily budget for ${row.name}`}
              className={symbol ? "h-7 w-28 pl-6 text-sm tabular-nums" : "h-7 w-28 text-sm"}
              disabled={disabled}
              onCommit={(next) => {
                const amount = next.trim()
                if (!parseGoogleAdsMoney(amount)) return false
                onAmount(amount)
                return undefined
              }}
              value={moneyInput(row.amount)}
            />
          </div>
          {row.unchanged ? <Badge variant="secondary">Already Set</Badge> : null}
        </div>
      ) : null}
      {row.delivery !== null ? (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted-foreground">Delivery</span>
          <SegmentedChoice
            ariaLabel={`Delivery for ${row.name}`}
            compact
            disabled={disabled}
            onChange={onDelivery}
            options={DELIVERY_OPTIONS}
            value={row.delivery}
          />
        </div>
      ) : null}
      {row.networkPriority !== null ? (
        <NetworkOrder disabled={disabled} onChange={onNetworks} row={row} />
      ) : null}
    </div>
  )
}

/** The live network order, then the new one on one line, opening its editor. */
function NetworkOrder({
  disabled,
  onChange,
  row,
}: {
  disabled: boolean
  onChange: (value: NetworkPriority | "account_default") => void
  row: BudgetRow
}) {
  const priority = row.networkPriority === "account_default" ? null : row.networkPriority
  return (
    <div className="grid min-w-0 gap-0.5 text-sm">
      <span className="text-muted-foreground wrap-anywhere whitespace-normal">
        Networks: {networkOrderText(row.was?.networkPriority ?? null)} →
      </span>
      <Popover>
        <PopoverTrigger
          render={
            <Button
              aria-label={`Edit the network order for ${row.name}`}
              className="h-auto min-h-7 min-w-0 justify-between gap-2 px-2 py-1 text-left font-normal whitespace-normal"
              disabled={disabled}
              size="sm"
              type="button"
              variant="ghost"
            />
          }
        >
          <span className="wrap-anywhere">{networkOrderText(requestedNetworkOrder(row))}</span>
          <PencilIcon className="text-muted-foreground shrink-0" />
        </PopoverTrigger>
        <PopoverContent align="start" className="w-[min(26rem,calc(100vw-2rem))] gap-3">
          <PopoverHeader>
            <PopoverTitle>Network Order</PopoverTitle>
            <PopoverDescription className="wrap-anywhere">
              {priority
                ? `Which networks ${row.name} spends on first. Include every network its campaigns show on.`
                : `${row.name} follows the account's order. Choose a network to spend on first to give it its own.`}
            </PopoverDescription>
          </PopoverHeader>
          <div className="grid gap-2">
            {EDITOR_NETWORKS.map((name) => (
              <NetworkRow
                key={name}
                disabled={disabled}
                name={name}
                onChange={onChange}
                priority={priority}
              />
            ))}
          </div>
          {priority ? (
            <Button
              className="w-fit"
              disabled={disabled}
              onClick={() => {
                onChange("account_default")
              }}
              size="sm"
              type="button"
              variant="outline"
            >
              Use Account Default
            </Button>
          ) : null}
        </PopoverContent>
      </Popover>
      {row.amount === null && row.unchanged ? (
        <Badge className="w-fit" variant="secondary">
          Already Set
        </Badge>
      ) : null}
    </div>
  )
}

/** One network: whether it spends first, after, or not at all, and its cap when it's after. */
function NetworkRow({
  disabled,
  name,
  onChange,
  priority,
}: {
  disabled: boolean
  name: Network
  onChange: (value: NetworkPriority) => void
  priority: NetworkPriority | null
}) {
  const tier = networkTier(priority, name)
  const cap = priority?.then.find((item) => item.network === name)?.cap ?? null
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="w-28 shrink-0 font-medium">{NETWORK_LABELS[name]}</span>
      <SegmentedChoice
        ariaLabel={`When ${NETWORK_LABELS[name]} spends`}
        compact
        disabled={disabled}
        onChange={(next) => {
          // A budget always has a network that spends first.
          const edited = withNetworkTier(priority, name, next)
          if (edited) onChange(edited)
        }}
        options={TIER_OPTIONS}
        value={tier}
      />
      {priority && tier === "then" ? (
        <span className="flex items-center gap-1">
          <CommittedInput
            ariaLabel={`Most of the budget ${NETWORK_LABELS[name]} can spend, as a percentage`}
            className="h-7 w-20 text-sm tabular-nums"
            disabled={disabled}
            onCommit={(next) => {
              const text = next.trim().replace(/%$/, "")
              const percent = Number(text)
              if (text !== "" && !(Number.isInteger(percent) && percent >= 0 && percent <= 100))
                return "A cap is a whole percentage from 0 to 100."
              onChange(withNetworkCap(priority, name, text === "" ? null : percent))
              return undefined
            }}
            placeholder="No cap"
            value={cap === null ? "" : String(cap)}
          />
          <span className="text-muted-foreground text-xs">% at most</span>
        </span>
      ) : null}
    </div>
  )
}

function ChangeBadge({ row }: { row: BudgetRow }) {
  const delta = dailyDelta(row)
  const variant = row.sharedBudget
    ? "secondary"
    : delta === null || delta === 0
      ? "outline"
      : delta > 0
        ? "success"
        : "warning"
  return <Badge variant={variant}>{changeText(row)}</Badge>
}
