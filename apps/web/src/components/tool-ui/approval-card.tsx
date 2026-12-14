// apps/web/src/components/tool-ui/approval-card.tsx

import { useCallback, useRef, useState, type ReactNode } from "react"
import { CheckIcon, WrenchIcon } from "lucide-react"

import { ApprovalFieldsSlot } from "@/components/tool-ui/approval-fields-slot"
import { ApprovalRequestFields } from "@/components/tool-ui/approval-request-fields"
import { approvalDisplayError } from "@/components/tool-ui/approval-args"
import { fieldOptionsError } from "@/components/tool-ui/field-options"
import { recordRowsValidity } from "@/components/tool-ui/records-field-values"
import { ApprovalStaticField } from "@/components/tool-ui/approval-static-field"
import type {
  ApprovalDecision,
  ApprovalFallbackField,
  ApprovalField,
  ToolApprovalDecisionControls,
} from "@/components/tool-ui/approval-types"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Field, FieldLabel } from "@/components/ui/field"
import { Skeleton } from "@/components/ui/skeleton"
import { Textarea } from "@/components/ui/textarea"
import { pluralize } from "@/lib/format"
import { isRecord } from "@/lib/guards"
import { cn } from "@/lib/utils"

export type {
  ApprovalDecision,
  ApprovalFallbackField,
  ApprovalField,
  ToolApprovalDecisionControls,
} from "./approval-types"
export { ApprovalRequestFields } from "./approval-request-fields"

const NO_FIELDS: ApprovalField[] = []
const NO_FALLBACK_FIELDS: ApprovalFallbackField[] = []
const NO_TAINT_SOURCES: { source_kind: string; source_ref: string }[] = []

export function ToolApprovalDecisionCard({
  activityId,
  approveLabel = "Approve",
  args,
  children,
  controls,
  fallbackFields = NO_FALLBACK_FIELDS,
  fields = NO_FIELDS,
  icon,
  label,
  prompt,
  title = label,
  toolName,
  validationError = null,
  derivedFromUntrusted = false,
  fieldsInSummary = false,
  taintSources = NO_TAINT_SOURCES,
}: {
  activityId: string
  approveLabel?: string
  args: unknown
  children?: ReactNode
  controls: ToolApprovalDecisionControls
  fallbackFields?: ApprovalFallbackField[]
  fields?: ApprovalField[]
  icon?: ReactNode
  label: string
  prompt?: string
  title?: string
  toolName: string
  validationError?: string | null
  derivedFromUntrusted?: boolean
  // The summary places the fields itself, from ApprovalFieldsSlot; they stay mounted so checks run.
  fieldsInSummary?: boolean
  taintSources?: { source_kind: string; source_ref: string }[]
}) {
  const [isDeclining, setIsDeclining] = useState(false)
  const [denialMessage, setDenialMessage] = useState("")
  const [invalidEntityFields, setInvalidEntityFields] = useState<Set<string>>(() => new Set())
  const disabled = controls.disabled ?? false
  const effectiveValidationError =
    validationError ??
    approvalDisplayError(args) ??
    (isRecord(args) ? fieldOptionsError(fields, { ...args, ...controls.decision.edits }) : null)
  const isDecided = controls.decision.decision !== "pending"
  const recordArgs = isRecord(args) ? args : null
  const hasInvalidRecordFields = fields.some((field) => {
    if (!field.editable || field.format !== "records") {
      return false
    }
    if (
      field.secondary &&
      !Object.hasOwn(controls.decision.edits, field.key) &&
      recordArgs?.[field.key] == null
    ) {
      return false
    }
    const value = controls.decision.edits[field.key] ?? recordArgs?.[field.key]
    const validity = recordRowsValidity(value, field.columns, field.min_rows)
    return !validity.isRecords || validity.error !== null
  })
  const handleEntityValidityChange = useCallback((key: string, valid: boolean) => {
    setInvalidEntityFields((current) => {
      const next = new Set(current)
      if (valid) {
        next.delete(key)
      } else {
        next.add(key)
      }
      return next
    })
  }, [])

  const requestFields = (
    <ApprovalRequestFields
      activityId={activityId}
      args={args}
      decision={controls.decision}
      disabled={disabled || isDecided}
      fallbackFields={fallbackFields}
      fields={fields}
      onEditsChange={(edits) => {
        controls.onDecisionChange({ decision: "pending", edits, message: "" })
      }}
      onEntityValidityChange={handleEntityValidityChange}
      toolName={toolName}
    />
  )

  return (
    <ToolApprovalCard
      decision={controls.decision.decision}
      footer={
        <ApprovalFooter
          approveLabel={approveLabel}
          approveDisabled={
            disabled ||
            invalidEntityFields.size > 0 ||
            hasInvalidRecordFields ||
            effectiveValidationError !== null
          }
          blockedReason={effectiveValidationError}
          controls={controls}
          disabled={disabled}
          isDeclining={isDeclining}
          label={label}
          onApprove={() => {
            controls.onDecisionChange({
              decision: "approved",
              edits:
                controls.decision.decision === "pending" ||
                controls.decision.decision === "approved"
                  ? controls.decision.edits
                  : {},
              message: "",
            })
          }}
          onBack={() => {
            setIsDeclining(false)
          }}
          onDecline={() => {
            if (controls.error) {
              controls.onDecisionChange({
                decision: "pending",
                edits: controls.decision.edits,
                message: "",
              })
            }
            setIsDeclining(true)
          }}
          onDeclineConfirm={() => {
            controls.onDecisionChange({ decision: "denied", edits: {}, message: denialMessage })
          }}
        />
      }
      icon={icon}
      {...(prompt ? { prompt } : {})}
      title={title}
    >
      {isDeclining && !isDecided ? (
        <ApprovalDenialMessageField
          disabled={disabled}
          id={`${activityId}-message`}
          onChange={setDenialMessage}
          value={denialMessage}
        />
      ) : (
        <>
          {derivedFromUntrusted ? <UntrustedDataNotice sources={taintSources} /> : null}
          {fieldsInSummary ? null : requestFields}
        </>
      )}
      {controls.decision.decision === "denied" && controls.decision.message ? (
        <ApprovalStaticField
          field={{
            key: "denial-message",
            label: "Message to Agent",
            value: controls.decision.message,
            format: "multiline",
          }}
        />
      ) : null}
      {fieldsInSummary ? (
        <ApprovalFieldsSlot value={isDeclining && !isDecided ? null : requestFields}>
          {children}
        </ApprovalFieldsSlot>
      ) : (
        children
      )}
    </ToolApprovalCard>
  )
}

function UntrustedDataNotice({
  sources,
}: {
  sources: { source_kind: string; source_ref: string }[]
}) {
  const references = sources.map((source) => source.source_ref).filter(Boolean)
  return (
    <Alert className="border-warning/40 bg-warning/5">
      <AlertTitle>Based on external data</AlertTitle>
      <AlertDescription>
        Review the action carefully. Its arguments were derived from external content that may not
        be accurate.
        {references.length > 0 ? ` Sources: ${references.join(", ")}.` : ""}
      </AlertDescription>
    </Alert>
  )
}

export function ToolApprovalCard({
  children,
  decision,
  footer,
  icon,
  prompt,
  title,
}: {
  children: ReactNode
  decision: ApprovalDecision["decision"]
  footer: ReactNode
  icon?: ReactNode
  prompt?: string
  title: string
}) {
  const awaitingDecision = decision === "pending"

  return (
    <section
      aria-label={`Approval request: ${title}`}
      className={cn(
        "bg-card flex w-full min-w-0 flex-col overflow-hidden rounded-lg border shadow-xs in-data-[slot=tool-result-card]:max-h-140",
        awaitingDecision && "border-warning/40"
      )}
    >
      <div className="flex min-w-0 shrink-0 items-start gap-3 px-4 pt-4">
        <div className="bg-muted text-muted-foreground mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg">
          {icon ?? <WrenchIcon className="size-4" />}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <h3 className="text-foreground text-sm font-medium">{title}</h3>
            {awaitingDecision ? (
              <Badge variant="warning">Requires Approval</Badge>
            ) : decision === "approved" ? (
              <span className="text-success inline-flex items-center gap-1 text-xs font-medium">
                Approved <CheckIcon className="size-3.5" />
              </span>
            ) : (
              <span className="text-muted-foreground text-xs font-medium">Declined</span>
            )}
          </div>
          {awaitingDecision && prompt ? (
            <p className="text-muted-foreground mt-1 text-sm leading-relaxed">{prompt}</p>
          ) : null}
        </div>
      </div>
      <div className="flex min-h-0 min-w-0 flex-col gap-3 overflow-y-auto px-4 py-4">
        {children}
      </div>
      <div className="border-border flex min-w-0 shrink-0 flex-col gap-2 border-t px-4 py-3">
        {footer}
      </div>
    </section>
  )
}

export function ToolApprovalLoadingCard() {
  return (
    <div aria-busy="true">
      <ToolApprovalCard
        decision="pending"
        footer={
          <div className="flex justify-end gap-2">
            <Skeleton className="h-8 w-16 rounded-md" />
            <Skeleton className="h-8 w-28 rounded-md" />
          </div>
        }
        prompt="Loading the action details and safety checks…"
        title="Preparing approval"
      >
        <div className="grid gap-2">
          <Skeleton className="h-14 w-full rounded-md" />
          <Skeleton className="h-14 w-full rounded-md" />
        </div>
        <span className="sr-only">Loading approval request</span>
      </ToolApprovalCard>
    </div>
  )
}

function ApprovalFooter({
  approveLabel,
  approveDisabled,
  blockedReason,
  controls,
  disabled,
  isDeclining,
  label,
  onApprove,
  onBack,
  onDecline,
  onDeclineConfirm,
}: {
  approveLabel: string
  approveDisabled: boolean
  // Why approval is waiting, shown beside the button so it can't be missed on a long card.
  blockedReason: string | null
  controls: ToolApprovalDecisionControls
  disabled: boolean
  isDeclining: boolean
  label: string
  onApprove: () => void
  onBack: () => void
  onDecline: () => void
  onDeclineConfirm: () => void
}) {
  const decision = controls.decision.decision
  return (
    <>
      {controls.error ? (
        <Alert variant="destructive">
          <AlertTitle>Couldn’t continue</AlertTitle>
          <AlertDescription>{controls.error}</AlertDescription>
        </Alert>
      ) : null}
      {decision !== "pending" && controls.pendingCount > 0 ? (
        <p className="text-muted-foreground text-xs">
          Waiting for your decision on {String(controls.pendingCount)} more{" "}
          {pluralize(controls.pendingCount, "request")}.
        </p>
      ) : null}
      <div
        aria-busy={controls.submitting || undefined}
        aria-label={`Decision for ${label}`}
        className="flex min-w-0 flex-wrap items-center justify-end gap-1"
        role="group"
      >
        {decision === "pending" && !isDeclining && !controls.error && blockedReason ? (
          <p aria-live="polite" className="text-destructive mr-auto min-w-0 text-xs wrap-anywhere">
            {blockedReason}
          </p>
        ) : null}
        {controls.error ? (
          <>
            <Button disabled={disabled} onClick={onDecline} size="sm" type="button" variant="ghost">
              Decline
            </Button>
            <Button disabled={disabled} onClick={controls.onRetry} size="sm" type="button">
              Try Again
            </Button>
          </>
        ) : decision === "pending" && isDeclining ? (
          <>
            <Button disabled={disabled} onClick={onBack} size="sm" type="button" variant="ghost">
              Back
            </Button>
            <Button
              disabled={disabled}
              onClick={onDeclineConfirm}
              size="sm"
              type="button"
              variant="destructive"
            >
              Decline Request
            </Button>
          </>
        ) : decision === "pending" ? (
          <>
            <Button disabled={disabled} onClick={onDecline} size="sm" type="button" variant="ghost">
              Decline
            </Button>
            <Button disabled={approveDisabled} onClick={onApprove} size="sm" type="button">
              {approveLabel}
            </Button>
          </>
        ) : controls.submitting ? (
          <Button disabled size="sm" type="button">
            {decision === "approved" ? "Approving…" : "Declining…"}
          </Button>
        ) : null}
      </div>
    </>
  )
}

export function ApprovalDenialMessageField({
  disabled,
  id,
  onChange,
  value,
}: {
  disabled: boolean
  id: string
  onChange: (value: string) => void
  value: string
}) {
  const didFocus = useRef(false)
  const focusOnMount = useCallback((node: HTMLTextAreaElement | null) => {
    if (node && !didFocus.current) {
      didFocus.current = true
      node.focus()
    }
  }, [])
  return (
    <Field>
      <FieldLabel htmlFor={id}>Tell the agent why (optional)</FieldLabel>
      <Textarea
        className="min-h-20"
        disabled={disabled}
        id={id}
        onChange={(event) => {
          onChange(event.currentTarget.value)
        }}
        placeholder="For example: use a different recipient"
        ref={focusOnMount}
        value={value}
      />
    </Field>
  )
}
