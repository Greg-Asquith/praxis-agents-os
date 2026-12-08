// apps/web/src/features/usage/components/usage-dashboard-panel.tsx

import { useState } from "react"
import { useSuspenseQuery } from "@tanstack/react-query"
import { ActivityIcon } from "lucide-react"

import { FilterMenu } from "@/components/ui/filter-menu"
import { DateRangePicker } from "@/components/ui/date-range-picker"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { EmptyState } from "@/components/ui/empty-state"
import { Skeleton } from "@/components/ui/skeleton"
import { Stat } from "@/components/ui/stat"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { currentUserQueryOptions } from "@/features/auth/api/get-current-user"
import { usePlatformUsageBreakdownQuery } from "@/features/usage/api/get-platform-usage-breakdown"
import { usePlatformUsageSummaryQuery } from "@/features/usage/api/get-platform-usage-summary"
import { useUsageBreakdownQuery } from "@/features/usage/api/get-usage-breakdown"
import { useUsageSummaryQuery } from "@/features/usage/api/get-usage-summary"
import { CostQualityPanel } from "@/features/usage/components/cost-quality-panel"
import { ModelPricingDialog } from "@/features/usage/components/model-pricing-dialog"
import { UsageBreakdownTable } from "@/features/usage/components/usage-breakdown-table"
import { UsageEmptyState } from "@/features/usage/components/usage-empty-state"
import { UsageTokenStats } from "@/features/usage/components/usage-token-stats"
import { UsageTrendChart } from "@/features/usage/components/usage-trend-chart"
import { formatUsd, groupPurposeBreakdownRows } from "@/features/usage/format"
import type {
  PlatformUsageDimension,
  UsageBreakdownRow,
  UsageDimension,
  UsageRange,
  UsageSummary,
} from "@/features/usage/types"
import {
  customUsageRange,
  MAX_USAGE_RANGE_DAYS,
  presetUsageRange,
  usagePeriodLabel,
  usageRangeDays,
  type UsagePeriod,
} from "@/features/usage/usage-range"
import { getErrorMessage } from "@/lib/api/errors"

const PERIOD_OPTIONS: readonly { label: string; value: UsagePeriod }[] = [
  { value: "7", label: "Last 7 Days" },
  { value: "30", label: "Last 30 Days" },
  { value: "90", label: "Last 90 Days" },
  { value: "custom", label: "Custom Range" },
]

const WORKSPACE_DIMENSIONS: { api: UsageDimension; label: string }[] = [
  { api: "agent", label: "Agents" },
  { api: "user", label: "People" },
  { api: "purpose", label: "AI Types" },
  { api: "model", label: "Models" },
]

const PLATFORM_DIMENSIONS: { api: PlatformUsageDimension; label: string }[] = [
  { api: "workspace", label: "Workspaces" },
  { api: "user", label: "People" },
  { api: "purpose", label: "AI Types" },
  { api: "model", label: "Models" },
]

export function UsageSettingsPanel() {
  const { data: user } = useSuspenseQuery(currentUserQueryOptions())

  if (!user.is_super_admin) {
    return <UsageDashboardPanel />
  }

  return (
    <Tabs defaultValue="workspace">
      <TabsList variant="line">
        <TabsTrigger value="workspace">This Workspace</TabsTrigger>
        <TabsTrigger value="platform">All Workspaces</TabsTrigger>
      </TabsList>
      <TabsContent value="workspace">
        <UsageDashboardPanel />
      </TabsContent>
      <TabsContent value="platform">
        <PlatformUsageDashboardPanel userId={user.id} />
      </TabsContent>
    </Tabs>
  )
}

function UsageDashboardPanel() {
  const controls = useUsageDashboardControls<UsageDimension>("agent")
  const summaryQuery = useUsageSummaryQuery(controls.range)
  const breakdownQuery = useUsageBreakdownQuery({
    ...controls.range,
    dimension: controls.dimension,
  })

  if (summaryQuery.isPending || breakdownQuery.isPending) {
    return <UsageDashboardSkeleton />
  }

  if (summaryQuery.isError || breakdownQuery.isError) {
    return <UsageDashboardError error={summaryQuery.error ?? breakdownQuery.error} />
  }

  return (
    <UsageDashboardView
      {...controls}
      dimensions={WORKSPACE_DIMENSIONS}
      isPlatform={false}
      rawRows={breakdownQuery.data.rows}
      summary={summaryQuery.data}
    />
  )
}

function PlatformUsageDashboardPanel({ userId }: { userId: string }) {
  const controls = useUsageDashboardControls<PlatformUsageDimension>("workspace")
  const summaryQuery = usePlatformUsageSummaryQuery(userId, controls.range)
  const breakdownQuery = usePlatformUsageBreakdownQuery(userId, {
    ...controls.range,
    dimension: controls.dimension,
  })

  if (summaryQuery.isPending || breakdownQuery.isPending) {
    return <UsageDashboardSkeleton />
  }

  if (summaryQuery.isError || breakdownQuery.isError) {
    return <UsageDashboardError error={summaryQuery.error ?? breakdownQuery.error} />
  }

  return (
    <UsageDashboardView
      {...controls}
      dimensions={PLATFORM_DIMENSIONS}
      isPlatform
      rawRows={breakdownQuery.data.rows}
      summary={summaryQuery.data}
    />
  )
}

function useUsageDashboardControls<Dimension extends string>(initialDimension: Dimension) {
  const [period, setPeriod] = useState<UsagePeriod>("30")
  const [dimension, setDimension] = useState<Dimension>(initialDimension)
  const [rangeAnchor] = useState(() => new Date())
  const [range, setRange] = useState(() => presetUsageRange(rangeAnchor, 30))

  // Custom Range starts from the days already on screen.
  function changePeriod(next: UsagePeriod) {
    setPeriod(next)
    setRange(
      next === "custom"
        ? customUsageRange(usageRangeDays(range))
        : presetUsageRange(rangeAnchor, Number(next))
    )
  }

  return {
    dimension,
    latestDay: rangeAnchor.toISOString().slice(0, 10),
    period,
    range,
    setDimension,
    changePeriod,
    setRange,
  }
}

function UsageDashboardView<Dimension extends string>({
  dimension,
  dimensions,
  isPlatform,
  latestDay,
  period,
  range,
  rawRows,
  setDimension,
  changePeriod,
  setRange,
  summary,
}: {
  dimension: Dimension
  dimensions: { api: Dimension; label: string }[]
  isPlatform: boolean
  latestDay: string
  period: UsagePeriod
  range: UsageRange
  rawRows: UsageBreakdownRow[]
  setDimension: (dimension: Dimension) => void
  changePeriod: (period: UsagePeriod) => void
  setRange: (range: UsageRange) => void
  summary: UsageSummary
}) {
  const rows = dimension === "purpose" ? groupPurposeBreakdownRows(rawRows) : rawRows
  const hasUsage =
    summary.totals.requests > 0 ||
    Object.values(summary.totals.tokens_by_class).some((value) => value > 0)

  return (
    <Card className="border-0 bg-transparent shadow-none ring-0">
      <CardHeader className="px-1">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <CardTitle>{isPlatform ? "Platform AI Usage" : "AI Usage"}</CardTitle>
            <CardDescription className="mt-1">
              {isPlatform
                ? "See which workspaces and people drive AI usage across the platform."
                : "Understand how your team uses models and where estimated costs come from."}
            </CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <ModelPricingDialog />
            <FilterMenu
              ariaLabel="Period"
              onChange={changePeriod}
              options={PERIOD_OPTIONS}
              value={period}
            />
            {period === "custom" ? (
              <DateRangePicker
                ariaLabel="Custom date range"
                latestDay={latestDay}
                maxDays={MAX_USAGE_RANGE_DAYS}
                onChange={(days) => {
                  setRange(customUsageRange(days))
                }}
                value={usageRangeDays(range)}
              />
            ) : null}
          </div>
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-6 px-1">
        {!hasUsage ? (
          <UsageEmptyState />
        ) : (
          <>
            <Stat
              label={`Estimated cost · ${usagePeriodLabel(period, range)}`}
              size="lg"
              value={formatUsd(summary.totals.estimated_cost_usd)}
              footnote="Estimated at the providers’ public API rates for the priced usage shown below."
            />
            <UsageTrendChart daily={summary.daily} />
            <UsageTokenStats tokens={summary.totals.tokens_by_class} />
            <section aria-labelledby="usage-breakdown-heading">
              <div className="mb-4 flex flex-wrap items-end justify-between gap-4">
                <div>
                  <h3 className="font-heading text-lg font-medium" id="usage-breakdown-heading">
                    What drives usage
                  </h3>
                  <p className="text-muted-foreground mt-1 text-sm">
                    Compare estimated cost, tokens, and provider requests.
                  </p>
                </div>
                <FilterMenu
                  ariaLabel="What to compare usage by"
                  label="By"
                  onChange={setDimension}
                  options={dimensions.map((item) => ({ value: item.api, label: item.label }))}
                  value={dimension}
                />
              </div>
              <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_18rem]">
                <UsageBreakdownTable rows={rows} />
                <CostQualityPanel coverage={summary.pricing_coverage} />
              </div>
            </section>
          </>
        )}
      </CardContent>
    </Card>
  )
}

function UsageDashboardError({ error }: { error: unknown }) {
  return (
    <EmptyState
      description={getErrorMessage(error)}
      icon={<ActivityIcon className="size-5" />}
      size="compact"
      title="Usage could not load"
    />
  )
}

function UsageDashboardSkeleton() {
  return (
    <div aria-label="Loading usage" className="flex flex-col gap-6" role="status">
      <Skeleton className="h-8 w-40" />
      <Skeleton className="h-28 w-full" />
      <Skeleton className="h-64 w-full" />
      <Skeleton className="h-48 w-full" />
    </div>
  )
}
