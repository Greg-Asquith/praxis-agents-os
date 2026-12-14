// apps/web/src/features/conversations/types.ts

import type { ActiveContextTargets } from "@/features/integrations/types"
import type { VendorConfirmation } from "@/components/tool-ui/approval-types"

export type AgentRunStatus =
  "pending" | "running" | "awaiting_approval" | "completed" | "failed" | "cancelled"

export type RunOutcome =
  "success" | "gate_failed" | "budget_exhausted" | "blocked" | "error" | "cancelled"

type ConversationSource = "direct" | "scheduled" | "delegated" | "event"
type AgentRunTrigger = "interactive" | "scheduled" | "delegated" | "event"

type ConversationCapabilities = {
  can_reply: boolean
  can_manage_sharing: boolean
  can_stop_sharing: boolean
}

export type Conversation = {
  access?: "owner"
  visibility?: "private" | "workspace"
  owner_name?: string | null
  capabilities?: ConversationCapabilities
  id: string
  user_id: string
  workspace_id: string
  created_by: string
  title: string | null
  description: string | null
  status: string
  metadata: Record<string, unknown> | null
  unread: boolean
  source: ConversationSource
  last_message_at: string | null
  active_agent_id: string | null
  agent_slug: string | null
  agent_name: string | null
  active_run_id: string | null
  active_run_status: AgentRunStatus | null
  needs_approval: boolean
  created_at: string
  updated_at: string
}

export type ConversationsListResponse<T extends ConversationDetail = Conversation> = {
  conversations: T[]
  total: number
  limit: number
  offset: number
}

export type ConversationMessage = {
  id: string
  conversation_id: string
  role: string
  parts: Record<string, unknown>
  metadata: Record<string, unknown> | null
  tool_name: string | null
  error: Record<string, unknown> | null
  sequence: number
  client_message_id: string | null
  created_at: string
  updated_at: string
}

export type ConversationMessagesResponse = {
  messages: ConversationMessage[]
  runs: Record<string, AgentRun>
  total: number
  has_more?: boolean
}

export type AgentRun = {
  id: string
  conversation_id: string
  agent_id: string
  workspace_id: string
  user_id: string
  parent_run_id: string | null
  delegation_depth: number
  trigger: AgentRunTrigger
  status: AgentRunStatus
  model_name: string | null
  started_at: string | null
  completed_at: string | null
  failed_at: string | null
  lease_expires_at: string | null
  error_code: string | null
  error_message: string | null
  outcome: RunOutcome | null
  completion_json: Record<string, unknown> | null
  created_at: string
  updated_at: string
}

export type ConversationActiveRunResponse = {
  root_run_id?: string | null
  root_conversation_id?: string | null
  active_run: AgentRun | null
  latest_run: AgentRun | null
  approval_revision?: string | null
  approval_expires_at?: string | null
}

export type AgentRunCancelResponse = {
  run: AgentRun
  local_cancel_delivered: boolean
}

export type ConversationCreateRequest = {
  agent_id: string
  user_prompt: string
  client_message_id?: string | null
  attachments?: string[]
  active_context?: ActiveContextTargets | null
}

export type ConversationTurnCreateRequest = {
  user_prompt: string
  client_message_id?: string | null
  attachments?: string[]
}

export type AgentRunResumeDecision = {
  approval_id: string
  tool_call_id: string
  decision: "approved" | "denied"
  message?: string | null
  override_args?: Record<string, unknown> | null
  vendor_choice?: string
}

export type AgentRunResumeRequest = {
  approval_revision: string
  decisions: AgentRunResumeDecision[]
}

export type PendingToolApproval = {
  root_run_id: string
  approval_id: string
  owner_run_id: string
  parent_tool_call_id?: string
  tool_call_id: string
  name: string
  args: unknown
  replay_args?: unknown
  delegation?: PendingDelegatedApproval | null
  derived_from_untrusted?: boolean
  taint_sources?: TaintSource[]
  vendor_confirmation?: VendorConfirmation
}

export type TaintSource = {
  source_kind: string
  source_ref: string
}

export type PendingDelegatedApproval = {
  parent_tool_call_id: string
  parent_tool_name: string
  child_agent_id: string
  child_agent_name: string
  child_conversation_id: string
  child_run_id: string
  pending_approval_count: number
}

export type AgentRunApprovalStateResponse = {
  approval_revision: string
  root_run_id?: string
  root_conversation_id?: string
  workflows?: PendingWorkflowState[]
  run_id: string
  conversation_id: string
  approvals: PendingToolApproval[]
  delegations: PendingDelegatedApproval[]
}

type NestedWorkflowTraceEntry = {
  tool_call_id: string
  tool_name: string
  summary: string
  status: "succeeded" | "failed" | "pending" | "denied"
  result_excerpt: string | null
  presentation_result?: unknown
  position: number
}

export type PendingWorkflowState = {
  root_run_id: string
  owner_run_id: string
  delegation?: PendingDelegatedApproval | null
  outer_tool_call_id: string
  code: string
  reason: string | null
  status: "suspended"
  nested_trace: NestedWorkflowTraceEntry[]
  trace_truncated: boolean
  pending: PendingToolApproval & { parent_tool_call_id: string }
  recovery: null
}

type PendingApprovalRun = {
  run_id: string
  conversation_id: string
  conversation_title: string | null
  agent_id: string | null
  agent_name: string | null
  awaiting_since: string
  pending_tool_names: string[]
  delegated_agent_names: string[]
}

export type PendingApprovalsListResponse = {
  items: PendingApprovalRun[]
  total: number
}

export type SharedConversation = Pick<
  Conversation,
  | "id"
  | "workspace_id"
  | "title"
  | "source"
  | "agent_name"
  | "created_at"
  | "updated_at"
  | "last_message_at"
  | "active_run_status"
> & {
  access: "viewer"
  visibility: "private" | "workspace"
  owner_name: string | null
  capabilities: ConversationCapabilities
}
export type ConversationDetail = Conversation | SharedConversation
