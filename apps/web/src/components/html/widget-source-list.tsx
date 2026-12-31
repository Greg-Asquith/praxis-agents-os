// apps/web/src/components/html/widget-source-list.tsx

import { PencilLineIcon, SearchIcon, SparklesIcon } from "lucide-react"
import { useId, useState, type ReactNode } from "react"

import { Button } from "@/components/ui/button"
import { ProviderMark } from "@/features/integrations/components/provider-mark"
import { pluralize } from "@/lib/format"
import { cn } from "@/lib/utils"
import {
  refreshRateLabel,
  type ArtifactAction,
  type ArtifactModelCall,
  type WidgetSource,
} from "@/lib/widgets"

const NO_ACTIONS: ArtifactAction[] = []
const NO_MODEL_CALLS: ArtifactModelCall[] = []

// What a widget or an Artifact reads, one line per account, for the person to check. A read with
// no account, such as a Knowledge Base search, gets a line under its own name. Each read and its
// settings are under Show Details. An Artifact's changes are listed after its reads, and what it
// asks a model after those.
export function WidgetSourceList({
  action,
  actions = NO_ACTIONS,
  modelCalls = NO_MODEL_CALLS,
  openIn = "Home",
  refreshMinutes = null,
  sources,
}: {
  // Sits beside the summary, so a long list never pushes it out of view.
  action?: ReactNode
  // What an Artifact can ask to change. A widget changes nothing.
  actions?: ArtifactAction[] | undefined
  // What an Artifact can ask the workspace's model. A widget asks nothing.
  modelCalls?: ArtifactModelCall[] | undefined
  // Where it has to be open for a read to happen.
  openIn?: string
  // The person's own rate, in place of each source's.
  refreshMinutes?: number | null
  sources: WidgetSource[]
}) {
  const [showsDetails, setShowsDetails] = useState(false)
  const listId = useId()
  if (sources.length === 0 && actions.length === 0 && modelCalls.length === 0) {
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
  const fastest = rates.size > 0 ? refreshRateLabel(Math.min(...rates)).toLowerCase() : ""
  const often = rates.size > 1 ? `as often as ${fastest}` : fastest
  return (
    <section className="grid min-w-0 gap-2 text-sm">
      {sources.length > 0 ? (
        <>
          <div className="flex min-w-0 flex-wrap items-start justify-between gap-x-4 gap-y-2">
            <div className="min-w-0 flex-1 basis-64">
              <h3 className="font-medium">
                Reads {accounts.size}{" "}
                {pluralize(accounts.size, readsOnlyAccounts ? "account" : "source")}{" "}
                {often || "when you ask"}
              </h3>
              <p className="text-muted-foreground text-xs">
                It uses your own access, only while {openIn} is open
                {actions.length > 0 ? "." : ", and changes nothing."}
              </p>
            </div>
            {action}
          </div>
          <ul className="divide-y border-y" id={`${listId}-reads`}>
            {[...accounts].map(([key, reads]) => (
              <WidgetAccountRow
                key={key}
                reads={reads}
                showsDetails={showsDetails}
                showsRates={rates.size > 1}
              />
            ))}
          </ul>
        </>
      ) : null}
      {actions.length > 0 ? (
        <div className={cn("grid min-w-0 gap-2", sources.length > 0 && "mt-2")}>
          <div className="min-w-0">
            <h3 className="font-medium">Changes It Can Ask For</h3>
            <p className="text-muted-foreground text-xs">Nothing changes unless you approve it.</p>
          </div>
          <ul className="divide-y border-y" id={`${listId}-changes`}>
            {actions.map((item) => (
              <ArtifactActionListRow action={item} key={item.key} showsDetails={showsDetails} />
            ))}
          </ul>
        </div>
      ) : null}
      {modelCalls.length > 0 ? (
        <div className={cn("grid min-w-0 gap-2", sources.length + actions.length > 0 && "mt-2")}>
          <div className="min-w-0">
            <h3 className="font-medium">What It Can Ask a Model</h3>
            <p className="text-muted-foreground text-xs">
              Only when you click. It sends what it shows to this workspace&apos;s model.
            </p>
          </div>
          <ul className="divide-y border-y" id={`${listId}-asks`}>
            {modelCalls.map((call) => (
              <li className="grid min-w-0 gap-1.5 py-2" key={call.key}>
                <div className="flex min-w-0 items-start gap-2.5">
                  <SparklesIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
                  <p className="min-w-0 font-medium wrap-break-word">{call.label}</p>
                </div>
                {showsDetails ? (
                  <div className="min-w-0 pl-6.5 text-xs">
                    <ListDetail label="Instructions" value={call.instructions} />
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <Button
        aria-controls={[
          sources.length > 0 && `${listId}-reads`,
          actions.length > 0 && `${listId}-changes`,
          modelCalls.length > 0 && `${listId}-asks`,
        ]
          .filter(Boolean)
          .join(" ")}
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

function ArtifactActionListRow({
  action,
  showsDetails,
}: {
  action: ArtifactAction
  showsDetails: boolean
}) {
  return (
    <li className="grid min-w-0 gap-1.5 py-2">
      <div className="flex min-w-0 items-start gap-2.5">
        {action.provider_key ? (
          <ProviderMark className="mt-0.5 shrink-0" providerKey={action.provider_key} />
        ) : (
          <PencilLineIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        )}
        <p className="min-w-0 wrap-break-word">
          <span className="font-medium">{action.label}</span>
          <span className="text-muted-foreground block text-xs">
            {action.tool_label}
            {action.account_label
              ? ` in ${[action.provider_label, action.account_label].filter(Boolean).join(" ")}`
              : null}
          </span>
        </p>
      </div>
      {showsDetails && (action.details.length > 0 || action.inputs.length > 0) ? (
        <div className="flex min-w-0 flex-wrap gap-x-4 gap-y-1 pl-6.5 text-xs">
          {action.details.map(({ label, value }) => (
            <ListDetail key={label} label={label} value={value} />
          ))}
          {action.inputs.length > 0 ? (
            <ListDetail
              label="The Artifact Fills In"
              value={action.inputs.map((input) => input.label).join(", ")}
            />
          ) : null}
        </div>
      ) : null}
    </li>
  )
}

function ListDetail({ label, value }: { label: string; value: string }) {
  return (
    <span className="flex max-w-full min-w-0 gap-1.5">
      <span className="text-muted-foreground shrink-0">{label}</span>
      <span className="max-h-24 min-w-0 overflow-y-auto wrap-break-word whitespace-pre-wrap">
        {value}
      </span>
    </span>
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
        <p className="min-w-0 wrap-break-word">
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
                <ListDetail key={label} label={label} value={value} />
              ))}
              {source.inputs?.length ? (
                <ListDetail
                  label="When You Ask, With"
                  value={source.inputs.map((input) => input.label).join(", ")}
                />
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
