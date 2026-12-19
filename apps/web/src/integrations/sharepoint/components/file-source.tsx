// apps/web/src/integrations/sharepoint/components/file-source.tsx

import { useEffect, useRef } from "react"

import type { ToolApprovalDecisionControls } from "@/components/tool-ui/approval-types"
import { Button } from "@/components/ui/button"
import { editApprovalFields } from "@/integrations/approval-edits"
import type { SharePointWriteArgs } from "@/integrations/sharepoint/lib/write-args"
import { workspaceFileHref } from "@/lib/file"
import { formatBytes } from "@/lib/format"

export function SharePointFileSource({
  args,
  controls,
  disabled,
}: {
  args: SharePointWriteArgs
  controls: ToolApprovalDecisionControls
  disabled: boolean
}) {
  const { onReview } = controls
  const { edits } = controls.decision
  const details = args.sourceDetails?.id === args.source?.id ? args.sourceDetails : null
  const uncheckedId =
    controls.decision.decision === "pending" && args.content === null && !details
      ? (args.source?.id ?? null)
      : null
  const picked = Object.hasOwn(edits, "source") || Object.hasOwn(edits, "content")
  const requestedId = useRef<string | null>(null)
  useEffect(() => {
    if (!uncheckedId) {
      requestedId.current = null
      return
    }
    // One automatic check per choice, so a failed check waits for the operator.
    if (!picked || disabled || !onReview || requestedId.current === uncheckedId) return
    requestedId.current = uncheckedId
    onReview()
  }, [disabled, onReview, picked, uncheckedId])

  if (args.fieldKey === "parent") return null
  const pending = controls.decision.decision === "pending"
  const restoreProposedText = () => {
    if (disabled) return
    const { content: _content, source: _source, ...rest } = edits
    controls.onDecisionChange({ decision: "pending", edits: rest, message: "" })
  }
  return (
    <div className="grid min-w-0 justify-items-start gap-2 text-sm">
      {args.source && args.content === null ? (
        <p className="text-muted-foreground text-xs">
          {details ? (
            <>
              {formatBytes(details.sizeBytes)} ·{" "}
              <a
                className="text-link hover:text-primary underline underline-offset-2"
                href={workspaceFileHref(details.id)}
                rel="noopener noreferrer"
                target="_blank"
              >
                Open File
              </a>
            </>
          ) : controls.submitting ? (
            "Checking this File…"
          ) : (
            "This File hasn’t been checked yet."
          )}
        </p>
      ) : null}
      {uncheckedId && !disabled && !controls.error && onReview ? (
        <Button onClick={onReview} size="sm" type="button" variant="outline">
          Check File
        </Button>
      ) : null}
      {pending && args.content !== null ? (
        <Button
          className="text-muted-foreground px-0"
          disabled={disabled}
          onClick={() => {
            editApprovalFields(controls, disabled, { content: null })
          }}
          size="sm"
          type="button"
          variant="ghost"
        >
          Use a File Instead
        </Button>
      ) : pending && Object.hasOwn(edits, "content") ? (
        <Button
          className="text-muted-foreground px-0"
          disabled={disabled}
          onClick={restoreProposedText}
          size="sm"
          type="button"
          variant="ghost"
        >
          Use the Proposed Text
        </Button>
      ) : null}
    </div>
  )
}
