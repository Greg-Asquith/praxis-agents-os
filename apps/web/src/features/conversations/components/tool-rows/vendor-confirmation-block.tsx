// apps/web/src/features/conversations/components/tool-rows/vendor-confirmation-block.tsx

import type { ComponentPropsWithoutRef } from "react"

import { MarkdownContent } from "@/components/markdown/markdown-content"
import { ToolApprovalCard } from "@/components/tool-ui/approval-card"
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
  confirmation,
  controls,
  fields,
  iconToken,
  title,
}: {
  confirmation: VendorConfirmation
  controls: ToolApprovalDecisionControls
  fields: ResolvedToolField[]
  iconToken: string | null
  title: string
}) {
  const provider = titleCaseToken(confirmation.provider_key, "The provider")
  const disabled = (controls.disabled ?? false) || controls.decision.decision !== "pending"
  const saved = confirmation.choices.filter((choice) => choice.saves_approval)

  function choose(choice: VendorConfirmationChoice) {
    controls.onDecisionChange(
      choice.declines
        ? { decision: "denied", edits: {}, message: "" }
        : { decision: "approved", edits: {}, message: "", vendorChoice: choice.value }
    )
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
      <ToolFieldGrid fields={fields} />
      {confirmation.message ? (
        <MarkdownContent content={confirmation.message} linkComponent={PlainLink} />
      ) : null}
      {saved.length > 0 ? (
        <p className="text-muted-foreground text-xs">
          {saved.map((choice) => `“${choice.label}”`).join(" and ")} tells {provider} to stop
          asking. The system can’t see or undo that choice.
        </p>
      ) : null}
    </ToolApprovalCard>
  )
}
