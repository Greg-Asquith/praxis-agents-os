// apps/web/src/integrations/sharepoint/components/write-summary.tsx

import { use } from "react"
import { useQuery } from "@tanstack/react-query"

import { ApprovalFieldsSlot } from "@/components/tool-ui/approval-fields-slot"
import type { ToolApprovalDecisionControls } from "@/components/tool-ui/approval-types"
import { entityReferenceHydrationQueryOptions } from "@/components/tool-ui/entity-reference-queries"
import { fieldLabelClass } from "@/components/tool-ui/field-styles"
import { ToolConversationContext } from "@/components/tool-ui/tool-conversation-context"
import type { EntityChoice } from "@/features/tools/types"
import { SharePointFileSource } from "@/integrations/sharepoint/components/file-source"
import type { SharePointWriteArgs } from "@/integrations/sharepoint/lib/write-args"

export function SharePointWriteSummary({
  args,
  controls,
  disabled,
  tool,
}: {
  args: SharePointWriteArgs
  controls: ToolApprovalDecisionControls
  disabled: boolean
  tool: string
}) {
  const fields = use(ApprovalFieldsSlot)
  const { choice, pending } = useDestinationLookup(args, tool)
  const replacing = args.fieldKey === "file"
  const destination = (
    <div className="grid min-w-0 gap-0.5 text-sm">
      <p className={fieldLabelClass}>{replacing ? "File to Replace" : "Saves To"}</p>
      {replacing ? (
        <p className="font-medium wrap-break-word">{choice?.label ?? args.destination?.label}</p>
      ) : null}
      <p className="text-muted-foreground wrap-break-word">
        {destinationLocation(args, choice, pending)}
      </p>
    </div>
  )
  return (
    <div className="grid min-w-0 gap-4">
      {replacing ? destination : null}
      <div className="grid min-w-0 gap-2">
        {fields}
        <SharePointFileSource args={args} controls={controls} disabled={disabled} />
      </div>
      {replacing ? null : destination}
    </div>
  )
}

function useDestinationLookup(args: SharePointWriteArgs, tool: string) {
  const conversationId = use(ToolConversationContext)
  const lookup = useQuery({
    ...entityReferenceHydrationQueryOptions({
      conversationId: conversationId ?? "",
      toolName: tool,
      fieldKey: args.fieldKey,
      dependentArgs: {},
      exactValues: args.destination ? [args.destination.value] : [],
    }),
    enabled: Boolean(conversationId && args.destination),
  })
  return {
    choice: lookup.data?.choices[0],
    pending: Boolean(conversationId && lookup.isPending),
  }
}

function destinationLocation(
  args: SharePointWriteArgs,
  choice: EntityChoice | undefined,
  pending: boolean
): string {
  const library = choice?.scope_label ?? args.library
  if (!args.destination) return `${library}, top level`
  const path = choice?.description?.split("\n").slice(1).join("\n")
  if (path) {
    // A file's own name is already shown above its location.
    const folder = args.fieldKey === "file" ? path.slice(0, path.lastIndexOf("/")) : path
    const parts = folder.split("/").filter(Boolean)
    return parts.length > 0 ? [library, ...parts].join(" › ") : `${library}, top level`
  }
  const name = args.fieldKey === "file" ? library : `${library} › ${args.destination.label}`
  return pending
    ? `${name}. Looking up the location…`
    : `${name}. Location unavailable. Check it in SharePoint before approving.`
}
