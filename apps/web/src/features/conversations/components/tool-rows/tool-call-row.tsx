// apps/web/src/features/conversations/components/tool-rows/tool-call-row.tsx

import { approvalActivityIdentity } from "@/lib/tool-activity-identity"

import { Component, use, type ErrorInfo, type ReactNode } from "react"
import { WrenchIcon } from "lucide-react"

import {
  SharedTranscriptContext,
  ToolConversationContext,
} from "@/components/tool-ui/tool-conversation-context"
import { approvalFallbackFields } from "@/components/tool-ui/approval-fallback-fields"
import { DeclinedResult } from "@/components/tool-ui/declined-result"
import { FanOutSkeleton } from "@/components/tool-ui/fan-out-shell"
import { ApprovalDecisionContext } from "@/features/conversations/approval-decision-context"
import { ApprovalDecisionBlock } from "@/features/conversations/components/tool-rows/approval-decision-block"
import { FailedToolCard } from "@/features/conversations/components/tool-rows/failed-tool-card"
import { ToolField, ToolFieldGrid } from "@/features/conversations/components/tool-rows/tool-field"
import {
  renderCustomToolCallRow,
  renderVendorConfirmationSummary,
} from "@/features/conversations/components/tool-rows/tool-call-row-registry"
import {
  ToolCallRowRendererContext,
  type ToolCallRowRenderProps,
} from "@/features/conversations/components/tool-rows/tool-call-row-renderer"
import { ToolUiIcon } from "@/features/conversations/components/tool-rows/tool-ui-icon"
import { VendorConfirmationBlock } from "@/features/conversations/components/tool-rows/vendor-confirmation-block"
import {
  ToolActivityRowHeader,
  ToolActivityRowShell,
} from "@/features/conversations/components/tool-rows/tool-activity-row-shell"
import {
  ActivityStatusIcon,
  ActivityStatusSuffix,
} from "@/features/conversations/components/tool-rows/tool-activity-status"
import {
  toolActivityVerb,
  toolStatusSuffix,
} from "@/features/conversations/components/tool-rows/tool-activity-status-values"
import { supportIdentifier } from "@/features/conversations/format"
import type { ToolActivity } from "@/features/conversations/message-parts"
import {
  autoUiFields,
  friendlyResultText,
  resolveUiFields,
  shortOutcomeMetric,
  toolUiApprovalPrompt,
  toolUiStatusLabel,
} from "@/features/conversations/tool-ui"
import type { ToolUi } from "@/features/tools/types"
import { useToolPresentations } from "@/features/tools/use-tool-presentations"
import { providerKeyForToolName, useIntegrationUiModule } from "@/integrations/registry"
import { normalizeOptionalText } from "@/lib/format"

type ToolCallRowProps = ToolCallRowRenderProps

export function ToolCallRow(props: ToolCallRowProps) {
  const shared = use(SharedTranscriptContext)
  if (shared && props.activity.status === "awaiting_approval") return null
  return <VisibleToolCallRow {...props} />
}

function VisibleToolCallRow({
  activity,
  compact = false,
  defaultOpen = false,
  live = false,
}: ToolCallRowProps) {
  const shared = use(SharedTranscriptContext)
  const conversationId = use(ToolConversationContext)
  const ownerConversationId =
    activity.delegate && activity.agentRunId === activity.delegate.runId
      ? activity.delegate.conversationId
      : null
  const presentationFor = useToolPresentations()
  const resolveApproval = use(ApprovalDecisionContext)
  const approvalDecision = shared ? undefined : (resolveApproval(activity) ?? undefined)
  const entry = presentationFor(activity.name)
  const providerKey = entry?.provider ?? providerKeyForToolName(activity.name)
  useIntegrationUiModule(providerKey)
  const ui = entry?.ui ?? null
  const title = entry?.label ?? activity.name
  const shouldOpen =
    defaultOpen ||
    approvalDecision !== undefined ||
    (live && (activity.status === "failed" || activity.status === "denied"))
  const vendorConfirmation = approvalDecision?.vendorConfirmation
  // A provider's own confirmation form replaces any presenter's approval card.
  const customRow = vendorConfirmation
    ? null
    : renderCustomToolCallRow({
        activity,
        ...(approvalDecision ? { approvalDecision } : {}),
        compact,
        defaultOpen: shouldOpen,
        live,
        label: title,
        providerKey,
        ui,
      })
  const supportLabel = entry ? null : supportIdentifier(activity.name)

  const hasArgs = activity.args !== undefined && activity.args !== null
  const hasResult = activity.result !== undefined && activity.result !== null
  const expandable =
    hasArgs ||
    hasResult ||
    approvalDecision !== undefined ||
    activity.status === "failed" ||
    activity.status === "denied"

  const argFields = ui?.arg_fields.length
    ? resolveUiFields(ui.arg_fields, activity.args)
    : autoUiFields(activity.args)
  const approvalOtherFields = approvalFallbackFields(activity.args, ui?.arg_fields ?? [])
  const resultFields = ui?.result_fields.length
    ? resolveUiFields(ui.result_fields, activity.result)
    : []
  const outcomeMetric =
    activity.status === "completed" && ui?.result_fields[0]
      ? shortOutcomeMetric(resolveUiFields([ui.result_fields[0]], activity.result))
      : null
  const resultText =
    (resultFields.length === 0 ? displayResultExcerpt(activity.resultExcerpt) : null) ??
    (resultFields.length === 0 ? friendlyResultText(activity.result) : null)
  const approvalPrompt = ui
    ? (toolUiApprovalPrompt(ui, activity) ?? fallbackApprovalPrompt(title))
    : fallbackApprovalPrompt(title)

  let defaultRow: ReactNode
  if (approvalDecision && vendorConfirmation) {
    defaultRow = (
      <VendorConfirmationBlock
        activityId={approvalActivityIdentity(activity)}
        confirmation={vendorConfirmation}
        controls={approvalDecision}
        fields={ui?.arg_fields.length ? [...argFields, ...approvalOtherFields] : argFields}
        iconToken={ui?.icon ?? null}
        summary={renderVendorConfirmationSummary(activity, providerKey)}
        title={normalizeOptionalText(ui?.approval_title) ?? title}
      />
    )
  } else if (approvalDecision) {
    defaultRow = (
      <ApprovalDecisionBlock
        activity={activity}
        approveLabel={normalizeOptionalText(ui?.approve_label) ?? "Approve"}
        controls={approvalDecision}
        fallbackFields={ui?.arg_fields.length ? approvalOtherFields : argFields}
        fields={ui?.arg_fields ?? []}
        iconToken={ui?.icon ?? null}
        label={title}
        prompt={approvalPrompt}
        title={normalizeOptionalText(ui?.approval_title) ?? title}
      />
    )
  } else if (activity.status === "failed" || activity.status === "stopped") {
    defaultRow = (
      <FailedToolCard
        activity={activity}
        argFields={argFields}
        defaultOpen={defaultOpen}
        label={title}
        iconToken={ui?.icon ?? null}
      />
    )
  } else if (!compact && activity.status === "running") {
    defaultRow = (
      <RunningToolCard
        headline={headlineForActivity(activity, title, ui)}
        iconToken={ui?.icon ?? null}
        stage={activity.progressStage ?? null}
      />
    )
  } else {
    const header = (
      <ToolActivityRowHeader
        expandable={expandable}
        icon={<ActivityStatusIcon fallbackIcon="tool" status={activity.status} />}
        label={
          <span className="inline-flex min-w-0 items-center gap-1.5">
            <ToolUiIcon token={ui?.icon ?? null} />
            <span className="min-w-0 truncate">{headlineForActivity(activity, title, ui)}</span>
          </span>
        }
        suffix={
          <ActivityStatusSuffix
            liveRunning={activity.status === "running"}
            status={activity.status}
            suffix={outcomeMetric ?? toolStatusSuffix(activity)}
          />
        }
        supportLabel={supportLabel}
      />
    )
    defaultRow = (
      <ToolActivityRowShell
        compact={compact}
        defaultOpen={shouldOpen}
        expandable={expandable}
        header={header}
      >
        {activity.status === "completed" ? (
          <>
            <ToolFieldGrid fields={resultFields} urlActions />
            {resultText ? (
              <ToolField
                field={{
                  key: "result",
                  label: activity.resultExcerpt ? "Recorded result" : "Result",
                  value: resultText,
                  format: "multiline",
                }}
              />
            ) : null}
            <ToolFieldGrid fields={argFields} />
          </>
        ) : activity.status === "denied" ? (
          <>
            <DeclinedResult
              description="This action was declined and was not performed."
              reason={activity.decisionReason}
            />
            <ToolFieldGrid fields={argFields} />
          </>
        ) : (
          <>
            <ToolFieldGrid fields={argFields} />
            <ToolFieldGrid fields={resultFields} />
            {resultText ? (
              <ToolField
                field={{
                  key: "result",
                  label: activity.resultExcerpt ? "Recorded result" : "Result",
                  value: resultText,
                  format: "multiline",
                }}
              />
            ) : null}
          </>
        )}
      </ToolActivityRowShell>
    )
  }

  const row = customRow ? (
    <ToolPresenterErrorBoundary fallback={defaultRow} key={`${activity.id}:${activity.status}`}>
      {customRow}
    </ToolPresenterErrorBoundary>
  ) : (
    defaultRow
  )
  return (
    <ToolConversationContext
      key={approvalDecision?.formKey ?? approvalActivityIdentity(activity)}
      value={shared ? null : (ownerConversationId ?? conversationId)}
    >
      <ToolCallRowRendererContext value={renderToolCallRow}>{row}</ToolCallRowRendererContext>
    </ToolConversationContext>
  )
}

function displayResultExcerpt(value: string | undefined): string | null {
  if (!value) {
    return null
  }
  if (value.includes("…[excerpt truncated]…")) {
    return "Detailed result preview was truncated. The script used the complete result."
  }
  return value
}

function renderToolCallRow(props: ToolCallRowRenderProps) {
  return <ToolCallRow {...props} />
}

class ToolPresenterErrorBoundary extends Component<
  { children: ReactNode; fallback: ReactNode },
  { failed: boolean }
> {
  override state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  override componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error("Tool row presenter failed while rendering; using the default row.", {
      error,
      componentStack: errorInfo.componentStack,
    })
  }

  override render() {
    return this.state.failed ? this.props.fallback : this.props.children
  }
}

function RunningToolCard({
  headline,
  iconToken,
  stage,
}: {
  headline: string
  iconToken: string | null
  stage: string | null
}) {
  return (
    <FanOutSkeleton
      heading={
        <span className="inline-flex min-w-0 items-center gap-2">
          {iconToken && iconToken !== "tool" ? (
            <ToolUiIcon token={iconToken} />
          ) : (
            <WrenchIcon className="text-muted-foreground size-4 shrink-0" />
          )}
          <span className="tool-activity-shimmer min-w-0 truncate">{headline}</span>
        </span>
      }
      label={`${headline}, in progress`}
      {...(stage ? { summary: stage } : {})}
      running
    />
  )
}

function headlineForActivity(activity: ToolActivity, title: string, ui: ToolUi | null) {
  if (activity.status === "awaiting_approval" && ui?.approval_title) {
    return `Permission needed: ${ui.approval_title}`
  }
  const uiLabel = ui ? toolUiStatusLabel(ui, activity) : null
  return uiLabel ?? `${toolActivityVerb(activity)} ${title}`
}

function fallbackApprovalPrompt(title: string) {
  return `The agent is asking to use ${title}.`
}
