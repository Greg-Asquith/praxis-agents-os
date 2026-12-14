// apps/web/src/features/conversations/stream/protocol.ts

import type { VendorConfirmation } from "@/components/tool-ui/approval-types"
import type {
  AgentRunStatus,
  Conversation,
  PendingDelegatedApproval,
  TaintSource,
} from "@/features/conversations/types"

export const STREAM_PROTOCOL_VERSION = "1"
export const STREAM_VERSION_HEADER = "X-Praxis-Stream-Version"

export const STREAM_EVENT_NAMES = [
  "conversation.created",
  "conversation.updated",
  "run.status",
  "message.start",
  "message.delta",
  "message.end",
  "tool.call",
  "tool.result",
  "tool.progress",
  "tool.approval_required",
  "workflow.state",
  "progress.review",
  "error",
  "done",
] as const

export type StreamEventName = (typeof STREAM_EVENT_NAMES)[number]

const STREAM_EVENT_NAME_SET: ReadonlySet<string> = new Set(STREAM_EVENT_NAMES)

type StreamEnvelope = {
  run_id: string
  conversation_id: string
  seq: number
  root_run_id?: string
  owner_run_id?: string
}

export type MessageChannel = "text" | "thinking"

export type WorkflowState = "started" | "suspended" | "completed" | "failed" | "cancelled"
export type ProgressReviewVerdict =
  "continue" | "steer_wrap_up" | "steer_stop_repeating" | "steer_refocus" | "ask_person"
export type StreamRunStatus = AgentRunStatus | "queued"

export type StreamError = {
  code: string
  message: string
}

export type StreamEvent =
  | {
      event: "conversation.created"
      data: StreamEnvelope & { conversation: Conversation }
    }
  | {
      event: "conversation.updated"
      data: StreamEnvelope & { conversation: Conversation }
    }
  | {
      event: "run.status"
      data: StreamEnvelope & { status: StreamRunStatus }
    }
  | {
      event: "message.start"
      data: StreamEnvelope & {
        message_id: string
        role: "assistant"
        channel: MessageChannel
      }
    }
  | {
      event: "message.delta"
      data: StreamEnvelope & { message_id: string; text: string }
    }
  | {
      event: "message.end"
      data: StreamEnvelope & { message_id: string }
    }
  | {
      event: "tool.call"
      data: StreamEnvelope & {
        tool_call_id: string
        name: string
        args: unknown
        parent_tool_call_id?: string
      }
    }
  | {
      event: "tool.result"
      data: StreamEnvelope & {
        tool_call_id: string
        name: string | null
        result: unknown
        outcome?: string | null
        reason?: string | null
        parent_tool_call_id?: string
      }
    }
  | {
      event: "tool.progress"
      data: StreamEnvelope & { tool_call_id: string; stage: string }
    }
  | {
      event: "tool.approval_required"
      data: StreamEnvelope & {
        root_run_id: string
        owner_run_id: string
        approval_id: string
        approval_revision: string
        tool_call_id: string
        name: string
        args: unknown
        replay_args?: unknown
        parent_tool_call_id?: string
        delegation?: PendingDelegatedApproval | null
        derived_from_untrusted?: boolean
        taint_sources?: TaintSource[]
        vendor_confirmation?: VendorConfirmation
      }
    }
  | {
      event: "workflow.state"
      data: StreamEnvelope & {
        tool_call_id: string
        state: WorkflowState
        output_excerpt?: string | null
        error_excerpt?: string | null
      }
    }
  | {
      event: "progress.review"
      data: StreamEnvelope & {
        review_id: string
        verdict: ProgressReviewVerdict
        reason: string
        steer_text: string | null
        review_number: number
      }
    }
  | {
      event: "error"
      data: StreamEnvelope & StreamError
    }
  | {
      event: "done"
      data: StreamEnvelope & { status: AgentRunStatus }
    }

export function isStreamEventName(value: string): value is StreamEventName {
  return STREAM_EVENT_NAME_SET.has(value)
}
