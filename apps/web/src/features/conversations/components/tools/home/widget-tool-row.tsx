// apps/web/src/features/conversations/components/tools/home/widget-tool-row.tsx

import { LayoutGridIcon } from "lucide-react"

import { WidgetSourceList } from "@/components/html/widget-source-list"
import { DeclinedResult } from "@/components/tool-ui/declined-result"
import { FanOutSkeleton } from "@/components/tool-ui/fan-out-shell"
import { ToolResultCard } from "@/components/tool-ui/result-card"
import { ToolHeading } from "@/components/tool-ui/tool-heading"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { SavedWidgetFrame } from "@/features/artifacts/components/saved-widget-frame"
import { ActivityStatusBadge } from "@/features/conversations/components/tool-rows/tool-activity-status"
import type { ToolActivity } from "@/features/conversations/message-parts"
import {
  artifactReferenceArg,
  artifactTitleArg,
} from "@/features/conversations/native-tools/artifact-tools"
import {
  CREATE_WIDGET_TOOL_NAME,
  SET_WIDGET_DATA_TOOL_NAME,
  UPDATE_WIDGET_TOOL_NAME,
  widgetToolResult,
  type WidgetToolResult,
} from "@/features/conversations/native-tools/widget-tools"
import { WidgetHomeButton } from "@/features/home/components/widget-home-button"
import { WidgetHomeSizeButton } from "@/features/home/components/widget-home-size-button"
import { WIDGET_SIZE_LABELS, type WidgetSize } from "@/lib/widgets"

const CREATE_COPY = {
  heading: "Create Widget",
  pastTense: "Created",
  runningLabel: "Building widget…",
  waitingLabel: "Waiting to save widget…",
}

const UPDATE_COPY = {
  heading: "Update Widget",
  pastTense: "Updated",
  runningLabel: "Updating widget…",
  waitingLabel: "Waiting to save widget…",
}

const DATA_COPY = {
  heading: "Update Widget Data",
  pastTense: "Updated data for",
  runningLabel: "Updating widget data…",
  waitingLabel: "Waiting to save widget data…",
}

export function WidgetToolRow({
  activity,
  defaultOpen,
}: {
  activity: ToolActivity
  defaultOpen: boolean
}) {
  const copy =
    activity.name === CREATE_WIDGET_TOOL_NAME
      ? CREATE_COPY
      : activity.name === SET_WIDGET_DATA_TOOL_NAME
        ? DATA_COPY
        : UPDATE_COPY
  const heading = <ToolHeading icon={LayoutGridIcon}>{copy.heading}</ToolHeading>
  const isRunning = activity.status === "running"
  const isDenied = activity.status === "denied"

  if (isRunning || activity.status === "awaiting_approval") {
    const summary = artifactTitleArg(activity.args) ?? artifactReferenceArg(activity.args)?.label
    return (
      <FanOutSkeleton
        heading={heading}
        label={isRunning ? copy.runningLabel : copy.waitingLabel}
        running={isRunning}
        {...(summary ? { summary } : {})}
      />
    )
  }

  const result = activity.status === "completed" ? widgetToolResult(activity.result) : null
  if (result) {
    const slot = result.slots.find((item) => item.key === result.key)
    const { size } = result
    if (size === null) {
      return (
        <ToolResultCard
          ariaLabel={`Updated data for ${result.title}`}
          defaultOpen={defaultOpen}
          details={[
            { label: "Artifact", value: result.title },
            ...(slot ? [{ label: "Data", value: slot.description }] : []),
          ]}
          heading={<ToolHeading icon={LayoutGridIcon}>Update Artifact Data</ToolHeading>}
          trailing={<ActivityStatusBadge status={activity.status} />}
        >
          <p className="min-w-0 text-sm">
            <a
              className="font-medium hover:underline"
              href={`/artifacts/${encodeURIComponent(result.artifact_id)}`}
            >
              {result.title}
            </a>{" "}
            <span className="text-muted-foreground">
              shows the new data the next time someone opens it.
            </span>
          </p>
        </ToolResultCard>
      )
    }
    return (
      <ToolResultCard
        ariaLabel={`${copy.pastTense} widget ${result.title}`}
        defaultOpen={defaultOpen}
        details={[
          { label: "Widget", value: result.title },
          slot
            ? { label: "Data", value: slot.description }
            : { label: "Size", value: WIDGET_SIZE_LABELS[size] },
        ]}
        heading={heading}
        trailing={<ActivityStatusBadge status={activity.status} />}
      >
        <SavedWidget
          offersSize={activity.name === UPDATE_WIDGET_TOOL_NAME}
          result={{ ...result, size }}
        />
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
function SavedWidget({
  offersSize,
  result,
}: {
  offersSize: boolean
  result: WidgetToolResult & { size: WidgetSize }
}) {
  const { artifact_id: artifactId, title, version_id: versionId } = result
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
          {offersSize ? <WidgetHomeSizeButton artifactId={artifactId} size={result.size} /> : null}
          <WidgetHomeButton artifactId={artifactId} />
        </div>
      </div>
      <div className="bg-muted/30 flex justify-center overflow-hidden rounded-lg border p-4">
        <SavedWidgetFrame
          artifactId={artifactId}
          settings={result}
          title={title}
          versionId={versionId}
        />
      </div>
      <WidgetSourceList sources={result.sources} />
    </div>
  )
}
