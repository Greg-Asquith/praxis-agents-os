// apps/web/src/features/conversations/components/tool-rows/vendor-confirmation-block.tsx

import { appConfig } from "@/config/app"
import { useState, type ComponentPropsWithoutRef, type ReactNode } from "react"

import { MarkdownContent } from "@/components/markdown/markdown-content"
import { ApprovalDenialMessageField, ToolApprovalCard } from "@/components/tool-ui/approval-card"
import { ApprovalStaticField } from "@/components/tool-ui/approval-static-field"
import type {
  ToolApprovalDecisionControls,
  VendorConfirmation,
  VendorConfirmationChoice,
} from "@/components/tool-ui/approval-types"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { ToolFieldGrid } from "@/features/conversations/components/tool-rows/tool-field"
import { ToolUiIcon } from "@/features/conversations/components/tool-rows/tool-ui-icon"
import type { ResolvedToolField } from "@/features/conversations/tool-ui"
import { titleCaseToken } from "@/lib/format"

// Provider text is untrusted, so its links show as text and are never followed.
function PlainLink({ children }: ComponentPropsWithoutRef<"a">) {
  return <span>{children}</span>
}

export function VendorConfirmationBlock({
  activityId,
  confirmation,
  controls,
  fields,
  iconToken,
  summary = null,
  title,
}: {
  activityId: string
  confirmation: VendorConfirmation
  controls: ToolApprovalDecisionControls
  fields: ResolvedToolField[]
  iconToken: string | null
  // The provider's own picture of the request; the plain field list stands in without one.
  summary?: ReactNode
  title: string
}) {
  const [declining, setDeclining] = useState<VendorConfirmationChoice | null>(null)
  const [denialMessage, setDenialMessage] = useState("")
  const provider = titleCaseToken(confirmation.provider_key, "The provider")
  const pending = controls.decision.decision === "pending"
  const disabled = (controls.disabled ?? false) || !pending
  const saved = confirmation.choices.filter((choice) => choice.saves_approval)

  function choose(choice: VendorConfirmationChoice) {
    if (choice.declines) {
      setDeclining(choice)
      return
    }
    controls.onDecisionChange({
      decision: "approved",
      edits: {},
      message: "",
      vendorChoice: choice.value,
    })
  }

  return (
    <ToolApprovalCard
      decision={controls.decision.decision}
      footer={
        <>
          {controls.error ? (
            <Alert variant="destructive">
              <AlertTitle>Couldn’t Continue</AlertTitle>
              <AlertDescription>{controls.error}</AlertDescription>
            </Alert>
          ) : null}
          <div
            aria-busy={controls.submitting || undefined}
            aria-label={`Answer for ${confirmation.title}`}
            className="flex min-w-0 flex-wrap items-center justify-end gap-1"
            role="group"
          >
            {controls.error ? (
              <Button
                disabled={controls.disabled}
                onClick={controls.onRetry}
                size="sm"
                type="button"
              >
                Try Again
              </Button>
            ) : declining && pending ? (
              <>
                <Button
                  disabled={disabled}
                  onClick={() => {
                    setDeclining(null)
                  }}
                  size="sm"
                  type="button"
                  variant="ghost"
                >
                  Back
                </Button>
                <Button
                  disabled={disabled}
                  onClick={() => {
                    controls.onDecisionChange({
                      decision: "denied",
                      edits: {},
                      message: denialMessage,
                    })
                  }}
                  size="sm"
                  type="button"
                  variant="destructive"
                >
                  {declining.label}
                </Button>
              </>
            ) : (
              confirmation.choices.map((choice, index) => (
                <Button
                  disabled={disabled}
                  key={choice.value}
                  onClick={() => {
                    choose(choice)
                  }}
                  size="sm"
                  type="button"
                  variant={choice.declines ? "ghost" : index === 0 ? "default" : "outline"}
                >
                  {choice.label}
                </Button>
              ))
            )}
          </div>
        </>
      }
      icon={iconToken && iconToken !== "tool" ? <ToolUiIcon token={iconToken} /> : undefined}
      prompt={`${provider} asks: ${confirmation.title}`}
      title={title}
    >
      {declining && pending ? (
        <ApprovalDenialMessageField
          disabled={disabled}
          id={`${activityId}-message`}
          onChange={setDenialMessage}
          value={denialMessage}
        />
      ) : (
        <>
          {summary ?? <ToolFieldGrid fields={fields} />}
          {confirmation.message ? (
            <Alert className="border-warning/40 bg-warning/5">
              <AlertTitle>From {provider}</AlertTitle>
              <AlertDescription>
                <MarkdownContent content={confirmation.message} linkComponent={PlainLink} />
              </AlertDescription>
            </Alert>
          ) : null}
          {saved.length > 0 ? (
            <p className="text-muted-foreground text-xs">
              {saved.map((choice) => `“${choice.label}”`).join(" and ")} tells {provider} to stop
              asking. {appConfig.shortName} can’t see or undo that choice.
            </p>
          ) : null}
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
    </ToolApprovalCard>
  )
}
