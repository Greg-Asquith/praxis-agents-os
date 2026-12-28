// apps/web/src/components/html/widget-source-list.tsx

import { SearchIcon } from "lucide-react"
import { useId, useState, type ReactNode } from "react"

import { Button } from "@/components/ui/button"
import { ProviderMark } from "@/features/integrations/components/provider-mark"
import { pluralize } from "@/lib/format"
import { refreshRateLabel, type WidgetSource } from "@/lib/widgets"

// What a widget or an Artifact reads, one line per account, for the person to check. A read with
// no account, such as a Knowledge Base search, gets a line under its own name. Each read and its
// settings are under Show Details.
export function WidgetSourceList({
  action,
  openIn = "Home",
  refreshMinutes = null,
  sources,
}: {
  // Sits beside the summary, so a long list never pushes it out of view.
  action?: ReactNode
  // Where it has to be open for a read to happen.
  openIn?: string
  // The person's own rate, in place of each source's.
  refreshMinutes?: number | null
  sources: WidgetSource[]
}) {
  const [showsDetails, setShowsDetails] = useState(false)
  const listId = useId()
  if (sources.length === 0) {
    return null
  }
  const accounts = new Map<string, WidgetSource[]>()
  for (const source of sources) {
    const key = source.provider_key
      ? `${source.provider_key}:${source.account_id ?? source.account_label ?? ""}`
      : `:${source.label}`
    accounts.set(key, [...(accounts.get(key) ?? []), source])
  }
  const readsOnlyAccounts = sources.every((source) => source.provider_key)
  // A source with inputs is read only when the person asks, so it has no rate.
  const rates = new Set(
    sources
      .filter((source) => !source.inputs?.length)
      .map((source) => refreshMinutes ?? source.refresh_minutes)
  )
  const fastest = refreshRateLabel(Math.min(...rates)).toLowerCase()
  const often = rates.size > 1 ? `as often as ${fastest}` : fastest
  return (
    <section className="grid min-w-0 gap-2 text-sm">
      <div className="flex min-w-0 flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-64">
          <h3 className="font-medium">
            Reads {accounts.size}{" "}
            {pluralize(accounts.size, readsOnlyAccounts ? "account" : "source")}{" "}
            {rates.size > 0 ? often : "when you ask"}
          </h3>
          <p className="text-muted-foreground text-xs">
            It uses your own access, only while {openIn} is open, and changes nothing.
          </p>
        </div>
        {action}
      </div>
      <ul className="divide-y border-y" id={listId}>
        {[...accounts].map(([key, reads]) => (
          <WidgetAccountRow
            key={key}
            reads={reads}
            showsDetails={showsDetails}
            showsRates={rates.size > 1}
          />
        ))}
      </ul>
      <Button
        aria-controls={listId}
        aria-expanded={showsDetails}
        className="justify-self-start px-0"
        onClick={() => {
          setShowsDetails(!showsDetails)
        }}
        size="sm"
        type="button"
        variant="link"
      >
        {showsDetails ? "Hide Details" : "Show Details"}
      </Button>
    </section>
  )
}

function WidgetAccountRow({
  reads,
  showsDetails,
  showsRates,
}: {
  reads: WidgetSource[]
  showsDetails: boolean
  showsRates: boolean
}) {
  const [first] = reads
  if (!first) {
    return null
  }
  return (
    <li className="grid min-w-0 gap-1.5 py-2">
      <div className="flex min-w-0 items-start gap-2.5">
        {first.provider_key ? (
          <ProviderMark className="mt-0.5 shrink-0" providerKey={first.provider_key} />
        ) : (
          // Every read with no account is a search.
          <SearchIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        )}
        <p className="min-w-0 break-words">
          {first.provider_key ? (
            <>
              {first.provider_label ? (
                <span className="font-medium">{first.provider_label} </span>
              ) : null}
              <span className="text-muted-foreground">{first.account_label}</span>
            </>
          ) : (
            <span className="font-medium">{first.label}</span>
          )}
        </p>
      </div>
      {showsDetails ? (
        <ul className="grid min-w-0 gap-1.5 pl-6.5 text-xs">
          {reads.map((source) => (
            <li className="flex min-w-0 flex-wrap gap-x-4 gap-y-1" key={source.key}>
              <span className="font-medium">{source.label}</span>
              {source.details.map(({ label, value }) => (
                <span className="flex max-w-full min-w-0 gap-1.5" key={label}>
                  <span className="text-muted-foreground shrink-0">{label}</span>
                  <span className="max-h-24 min-w-0 overflow-y-auto break-words whitespace-pre-wrap">
                    {value}
                  </span>
                </span>
              ))}
              {source.inputs?.length ? (
                <span className="flex max-w-full min-w-0 gap-1.5">
                  <span className="text-muted-foreground shrink-0">When You Ask, With</span>
                  <span className="min-w-0 break-words">
                    {source.inputs.map((input) => input.label).join(", ")}
                  </span>
                </span>
              ) : showsRates ? (
                <span className="text-muted-foreground">
                  {refreshRateLabel(source.refresh_minutes)}
                </span>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </li>
  )
}
