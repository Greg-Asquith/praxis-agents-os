// apps/web/src/integrations/sharepoint/lib/approval-fields.ts

import type { ApprovalField } from "@/components/tool-ui/approval-types"
import type { SharePointWriteArgs } from "@/integrations/sharepoint/lib/write-args"

// The summary names the file being replaced, and the server checks its version.
const SUMMARY_FIELDS = new Set(["file", "expected_version"])

/** Keeps the fields an operator can act on: the text or the File, never both. */
export function sharePointApprovalFields(
  fields: ApprovalField[],
  proposed: SharePointWriteArgs | null,
  current: SharePointWriteArgs | null
): ApprovalField[] {
  const usesText = (current ?? proposed)?.content != null
  return fields.flatMap((field) => {
    if (SUMMARY_FIELDS.has(field.key)) return []
    if (field.key === "content") return usesText ? [field] : []
    if (field.key !== "source") return [field]
    if (usesText) return []
    const label = proposed?.fieldKey === "file" ? "Replace With" : "File"
    // A proposed File can be swapped but not cleared, so the picker needs no Clear button.
    return [{ ...field, label, secondary: !proposed?.source, show_empty: true }]
  })
}
