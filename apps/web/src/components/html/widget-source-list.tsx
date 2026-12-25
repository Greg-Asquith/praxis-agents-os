// apps/web/src/components/html/widget-source-list.tsx

import { refreshRateLabel, type WidgetSource } from "@/lib/widgets"

// What a widget reads, for the person to check before they add it to Home and after.
export function WidgetSourceList({
  refreshMinutes = null,
  sources,
}: {
  // The person's own rate, in place of each source's.
  refreshMinutes?: number | null
  sources: WidgetSource[]
}) {
  if (sources.length === 0) {
    return null
  }
  return (
    <section className="grid min-w-0 gap-2 text-sm">
      <div>
        <h3 className="font-medium">What This Widget Reads</h3>
        <p className="text-muted-foreground text-xs">
          It uses your own access, only while Home is open, and changes nothing.
        </p>
      </div>
      <ul className="divide-y rounded-lg border">
        {sources.map((source) => (
          <li className="grid min-w-0 gap-1.5 px-3 py-2.5" key={source.key}>
            <div className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-3">
              <p className="min-w-0 break-words">
                <span className="font-medium">{source.label}</span>{" "}
                <span className="text-muted-foreground">from {source.account_label}</span>
              </p>
              <p className="text-muted-foreground shrink-0 text-xs">
                {refreshRateLabel(refreshMinutes ?? source.refresh_minutes)}
              </p>
            </div>
            {source.details.length > 0 ? (
              <dl className="grid min-w-0 grid-cols-[minmax(0,auto)_minmax(0,1fr)] gap-x-4 gap-y-1 text-xs">
                {source.details.map(({ label, value }) => (
                  <div className="contents" key={label}>
                    <dt className="text-muted-foreground">{label}</dt>
                    <dd className="max-h-24 min-w-0 overflow-y-auto break-words whitespace-pre-wrap">
                      {value}
                    </dd>
                  </div>
                ))}
              </dl>
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  )
}
