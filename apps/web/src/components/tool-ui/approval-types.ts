// apps/web/src/components/tool-ui/approval-types.ts

import type { EditedValues } from "@/components/tool-ui/edited-values"
import type {
  ResolvedToolField,
  ToolFieldColumn,
  ToolFieldFormat,
  ToolFieldWidth,
} from "@/components/tool-ui/field-resolution"

export type ApprovalDecision =
  | { decision: "pending"; edits: EditedValues; message: "" }
  | { decision: "approved"; edits: EditedValues; message: ""; vendorChoice?: string }
  | { decision: "denied"; edits: EditedValues; message: string }

export type VendorConfirmationChoice = {
  value: string
  label: string
  declines: boolean
  saves_approval: boolean
}

// A provider's own confirmation form, such as Google's, shown in place of Approve and Decline.
export type VendorConfirmation = {
  provider_key: string
  title: string
  message: string
  choices: VendorConfirmationChoice[]
}

export type ToolApprovalDecisionControls = {
  formKey?: string
  decision: ApprovalDecision
  disabled?: boolean
  error: string | null
  onDecisionChange: (decision: ApprovalDecision) => void
  onRetry: () => void
  onReview?: () => void
  // Card state that a review's redraw would lose, such as items the operator cancelled.
  retained?: unknown
  onRetain?: (value: unknown) => void
  pendingCount: number
  submitting: boolean
  vendorConfirmation?: VendorConfirmation
}

export type ApprovalField = {
  columns?: ToolFieldColumn[]
  editable: boolean
  format: ToolFieldFormat
  key: string
  label: string
  min_rows: number
  options: string[]
  options_by_field?: string | null
  show_empty?: boolean
  width?: ToolFieldWidth
  options_by_value?: Record<string, string[]>
  option_labels?: Record<string, string>
  placeholder: string
  secondary: boolean
  entity_kind?: string | null
  depends_on?: string[]
}

export type ApprovalFallbackField = ResolvedToolField
