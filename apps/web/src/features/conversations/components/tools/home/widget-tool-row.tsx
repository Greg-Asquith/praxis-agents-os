// apps/web/src/features/conversations/components/tools/home/widget-tool-row.tsx

import { LayoutGridIcon } from "lucide-react"

import { WidgetFrame } from "@/components/html/widget-frame"
import { DeclinedResult } from "@/components/tool-ui/declined-result"
import { FanOutSkeleton } from "@/components/tool-ui/fan-out-shell"
import { ToolResultCard } from "@/components/tool-ui/result-card"
import { ToolHeading } from "@/components/tool-ui/tool-heading"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { artifactViewUrlQueryOptions } from "@/features/artifacts/api/create-view-url"
import { ActivityStatusBadge } from "@/features/conversations/components/tool-rows/tool-activity-status"
import type { ToolActivity } from "@/features/conversations/message-parts"
import {
  artifactReferenceArg,
  artifactTitleArg,
} from "@/features/conversations/native-tools/artifact-tools"
import {
  CREATE_WIDGET_TOOL_NAME,
  widgetToolResult,
  type WidgetToolResult,
} from "@/features/conversations/native-tools/widget-tools"
import { WidgetHomeButton } from "@/features/home/components/widget-home-button"
import { WidgetHomeSizeButton } from "@/features/home/components/widget-home-size-button"
import { WIDGET_SIZE_LABELS } from "@/lib/widgets"

const CREATE_COPY = {
  heading: "Create Widget",
  pastTense: "Created",
  runningLabel: "Building widget…",
}

const UPDATE_COPY = {
  heading: "Update Widget",
  pastTense: "Updated",
  runningLabel: "Updating widget…",
}

export function WidgetToolRow({
  activity,
  defaultOpen,
}: {
  activity: ToolActivity
  defaultOpen: boolean
}) {
  const isCreate = activity.name === CREATE_WIDGET_TOOL_NAME
  const copy = isCreate ? CREATE_COPY : UPDATE_COPY
  const heading = <ToolHeading icon={LayoutGridIcon}>{copy.heading}</ToolHeading>
  const isRunning = activity.status === "running"
  const isDenied = activity.status === "denied"

  if (isRunning || activity.status === "awaiting_approval") {
    const summary = artifactTitleArg(activity.args) ?? artifactReferenceArg(activity.args)?.label
    return (
      <FanOutSkeleton
        heading={heading}
        label={isRunning ? copy.runningLabel : "Waiting to save widget…"}
        running={isRunning}
        {...(summary ? { summary } : {})}
      />
    )
  }

  const result = activity.status === "completed" ? widgetToolResult(activity.result) : null
  if (result) {
    return (
      <ToolResultCard
        ariaLabel={`${copy.pastTense} widget ${result.title}`}
        defaultOpen={defaultOpen}
        details={[
          { label: "Widget", value: result.title },
          { label: "Size", value: WIDGET_SIZE_LABELS[result.size] },
        ]}
        heading={heading}
        trailing={<ActivityStatusBadge status={activity.status} />}
      >
        <SavedWidget isCreate={isCreate} result={result} />
      </ToolResultCard>
    )
  }

  return (
    <ToolResultCard
      ariaLabel={`${copy.heading} ${isDenied ? "declined" : "failed"}`}
      defaultOpen
      details={[{ label: "Action", value: copy.heading }]}
      heading={heading}
      trailing={<ActivityStatusBadge status={activity.status} />}
    >
      {isDenied ? (
        <DeclinedResult
          description="This widget change was declined. Nothing was saved."
          reason={activity.decisionReason}
        />
      ) : (
        <Alert variant="destructive">
          <AlertTitle>What Went Wrong</AlertTitle>
          <AlertDescription className="whitespace-pre-wrap">
            {typeof activity.result === "string" && activity.result.trim()
              ? activity.result
              : "The widget change did not finish. No result was confirmed."}
          </AlertDescription>
        </Alert>
      )}
    </ToolResultCard>
  )
}

// The card mounts this only while it is open, so a long conversation doesn't run every widget in it.
function SavedWidget({ isCreate, result }: { isCreate: boolean; result: WidgetToolResult }) {
  const { artifact_id: artifactId, size, title, version_id: versionId } = result
  return (
    <div className="grid min-w-0 gap-3">
      <div className="flex min-w-0 flex-wrap items-start justify-between gap-2">
        <a
          className="min-w-0 truncate py-1 text-sm font-medium hover:underline"
          href={`/artifacts/${encodeURIComponent(artifactId)}`}
        >
          {title}
        </a>
        <div className="flex flex-wrap items-start gap-2">
          {isCreate ? null : <WidgetHomeSizeButton artifactId={artifactId} size={size} />}
          <WidgetHomeButton artifactId={artifactId} />
        </div>
      </div>
      <div className="bg-muted/30 flex justify-center overflow-hidden rounded-lg border p-4">
        <WidgetFrame
          size={size}
          title={title}
          viewUrlQuery={artifactViewUrlQueryOptions(artifactId, versionId)}
        />
      </div>
    </div>
  )
}
