// apps/web/src/features/usage/components/model-pricing-dialog.tsx

import { useMemo, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { InfoIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { DataTable, type DataColumn, type DataTableTab } from "@/components/ui/data-table"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { modelCatalogQueryOptions } from "@/features/models/api/list-model-catalog"
import { useModelPricingQuery } from "@/features/usage/api/get-model-pricing"
import { modelPricingRows } from "@/features/usage/format"
import type { ModelPricing } from "@/features/usage/types"

const COLUMNS: DataColumn[] = [
  { key: "model", kind: "text", label: "Model", width: 220 },
  { key: "provider", kind: "text", label: "Provider", width: 140 },
  { key: "input", kind: "currency", currencyCode: "USD", label: "Input" },
  { key: "cache_read", kind: "currency", currencyCode: "USD", label: "Cache Read" },
  { key: "cache_write", kind: "currency", currencyCode: "USD", label: "Cache Write" },
  { key: "output", kind: "currency", currencyCode: "USD", label: "Output" },
  { key: "model_id", kind: "id", label: "Model ID", hidden: true },
]

const ROW_NOUN = ["model", "models"] as const

export function ModelPricingDialog() {
  const [open, setOpen] = useState(false)
  const query = useModelPricingQuery(open)

  return (
    <Dialog open={open} onOpenChange={setOpen} disablePointerDismissal>
      <DialogTrigger render={<Button variant="outline" size="sm" />}>
        <InfoIcon data-icon="inline-start" />
        Model Pricing
      </DialogTrigger>
      <DialogContent className="flex h-[min(52rem,calc(100dvh-2rem))] min-h-0 flex-col gap-4 overflow-hidden sm:max-w-5xl">
        <DialogHeader className="shrink-0 pr-8">
          <DialogTitle>Model Pricing</DialogTitle>
          <DialogDescription>
            USD per million tokens, used to estimate your AI usage costs.
            {query.data ? ` Rates as of ${query.data.as_of}.` : null} Longer prompts and some
            regions cost more.
          </DialogDescription>
        </DialogHeader>
        {query.isPending ? (
          <p role="status" className="text-muted-foreground py-4">
            Loading model pricing…
          </p>
        ) : query.isError ? (
          <div className="flex items-center justify-between gap-3" role="alert">
            <p>Model pricing could not load.</p>
            <Button variant="outline" size="sm" onClick={() => void query.refetch()}>
              Try again
            </Button>
          </div>
        ) : (
          <ModelPricingTable pricing={query.data} />
        )}
      </DialogContent>
    </Dialog>
  )
}

function ModelPricingTable({ pricing }: { pricing: ModelPricing }) {
  // Without the catalogue the table still lists every rate, under raw model IDs.
  const catalog = useQuery(modelCatalogQueryOptions())
  const rows = useMemo(() => modelPricingRows(pricing, catalog.data), [catalog.data, pricing])
  const tabs = useMemo<DataTableTab[]>(() => {
    const providers = [...new Set(rows.map((row) => row.provider))]
    return [
      {
        id: "available",
        label: "Available Here",
        match: (row) => row["available"] === true,
        hideWhenEmpty: true,
      },
      { id: "all", label: "All Models", match: () => true },
      ...providers.map((provider) => ({
        id: `provider:${provider}`,
        label: provider,
        match: (row: Record<string, unknown>) => row["provider"] === provider,
      })),
    ]
  }, [rows])

  return (
    <div className="min-h-0 flex-1 overflow-auto">
      <DataTable
        columns={COLUMNS}
        exportFilename="model-pricing.csv"
        rowDetails={false}
        rowNoun={ROW_NOUN}
        rows={rows}
        searchable
        tabs={tabs}
      />
    </div>
  )
}
