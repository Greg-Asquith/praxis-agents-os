// apps/web/src/features/conversations/stream/validation.ts

import type { VendorConfirmation } from "@/components/tool-ui/approval-types"
import type {
  AgentRunStatus,
  Conversation,
  PendingDelegatedApproval,
} from "@/features/conversations/types"
import type {
  MessageChannel,
  ProgressReviewVerdict,
  StreamEvent,
  StreamEventName,
  StreamRunStatus,
  WorkflowState,
} from "@/features/conversations/stream/protocol"
import { isNonNegativeInteger, isOneOf, isPositiveInteger, isRecord } from "@/lib/guards"

export const AGENT_RUN_STATUSES: ReadonlySet<AgentRunStatus> = new Set([
  "pending",
  "running",
  "awaiting_approval",
  "completed",
  "failed",
  "cancelled",
])
export const STREAM_RUN_STATUSES: ReadonlySet<StreamRunStatus> = new Set([
  ...AGENT_RUN_STATUSES,
  "queued",
])

export const CONVERSATION_SOURCES: ReadonlySet<Conversation["source"]> = new Set([
  "direct",
  "scheduled",
  "delegated",
  "event",
])

export const MESSAGE_CHANNELS: ReadonlySet<MessageChannel> = new Set(["text", "thinking"])
export const WORKFLOW_STATES: ReadonlySet<WorkflowState> = new Set([
  "started",
  "suspended",
  "completed",
  "failed",
  "cancelled",
])

export const PROGRESS_REVIEW_VERDICTS: ReadonlySet<ProgressReviewVerdict> = new Set([
  "continue",
  "steer_wrap_up",
  "steer_stop_repeating",
  "steer_refocus",
  "ask_person",
])

type StreamEnvelope = {
  run_id: string
  conversation_id: string
  seq: number
  root_run_id?: string
  owner_run_id?: string
}

export function parseStreamEvent(eventName: StreamEventName, value: unknown): StreamEvent {
  const data = requiredRecord(eventName, "data", value)
  const envelope = parseEnvelope(eventName, data)

  switch (eventName) {
    case "conversation.created":
      return {
        event: "conversation.created",
        data: {
          ...envelope,
          conversation: parseConversation(eventName, data["conversation"]),
        },
      }
    case "conversation.updated":
      return {
        event: "conversation.updated",
        data: {
          ...envelope,
          conversation: parseConversation(eventName, data["conversation"]),
        },
      }
    case "run.status":
      return {
        event: "run.status",
        data: {
          ...envelope,
          status: requiredStreamRunStatus(eventName, "data.status", data["status"]),
        },
      }
    case "message.start": {
      const channel = requiredEnum(
        eventName,
        "data.channel",
        data["channel"],
        MESSAGE_CHANNELS,
        "a supported message channel"
      )
      return {
        event: "message.start",
        data: {
          ...envelope,
          message_id: requiredNonEmptyString(eventName, "data.message_id", data["message_id"]),
          role: requiredLiteral(eventName, "data.role", data["role"], "assistant"),
          channel,
        },
      }
    }
    case "message.delta":
      return {
        event: "message.delta",
        data: {
          ...envelope,
          message_id: requiredNonEmptyString(eventName, "data.message_id", data["message_id"]),
          text: requiredString(eventName, "data.text", data["text"]),
        },
      }
    case "message.end":
      return {
        event: "message.end",
        data: {
          ...envelope,
          message_id: requiredNonEmptyString(eventName, "data.message_id", data["message_id"]),
        },
      }
    case "tool.call": {
      const parentToolCallId = optionalNullableNonEmptyString(
        eventName,
        data,
        "parent_tool_call_id"
      )
      return {
        event: "tool.call",
        data: {
          ...envelope,
          tool_call_id: requiredNonEmptyString(
            eventName,
            "data.tool_call_id",
            data["tool_call_id"]
          ),
          name: requiredNonEmptyString(eventName, "data.name", data["name"]),
          args: requiredField(eventName, data, "args"),
          ...(parentToolCallId === undefined ? {} : { parent_tool_call_id: parentToolCallId }),
        },
      }
    }
    case "tool.result": {
      const name = requiredNullableNonEmptyString(eventName, "data.name", data["name"])
      const outcome = optionalNullableString(eventName, data, "outcome")
      const reason = optionalNullableString(eventName, data, "reason")
      const parentToolCallId = optionalNullableNonEmptyString(
        eventName,
        data,
        "parent_tool_call_id"
      )
      return {
        event: "tool.result",
        data: {
          ...envelope,
          tool_call_id: requiredNonEmptyString(
            eventName,
            "data.tool_call_id",
            data["tool_call_id"]
          ),
          name,
          result: requiredField(eventName, data, "result"),
          ...(outcome === undefined ? {} : { outcome }),
          ...(reason === undefined ? {} : { reason }),
          ...(parentToolCallId === undefined ? {} : { parent_tool_call_id: parentToolCallId }),
        },
      }
    }
    case "tool.progress":
      return {
        event: "tool.progress",
        data: {
          ...envelope,
          tool_call_id: requiredNonEmptyString(
            eventName,
            "data.tool_call_id",
            data["tool_call_id"]
          ),
          stage: requiredNonEmptyString(eventName, "data.stage", data["stage"]),
        },
      }
    case "tool.approval_required": {
      const replayArgs = optionalField(data, "replay_args")
      const parentToolCallId = optionalNullableNonEmptyString(
        eventName,
        data,
        "parent_tool_call_id"
      )
      const delegation = optionalNullableDelegation(eventName, data)
      const derivedFromUntrusted = optionalNullableBoolean(
        eventName,
        data,
        "derived_from_untrusted"
      )
      const taintSources = optionalTaintSources(eventName, data)
      const vendorConfirmation = optionalVendorConfirmation(eventName, data)
      return {
        event: "tool.approval_required",
        data: {
          ...envelope,
          root_run_id: requiredNonEmptyString(eventName, "data.root_run_id", data["root_run_id"]),
          owner_run_id: requiredNonEmptyString(
            eventName,
            "data.owner_run_id",
            data["owner_run_id"]
          ),
          approval_id: requiredNonEmptyString(eventName, "data.approval_id", data["approval_id"]),
          approval_revision: requiredNonEmptyString(
            eventName,
            "data.approval_revision",
            data["approval_revision"]
          ),
          tool_call_id: requiredNonEmptyString(
            eventName,
            "data.tool_call_id",
            data["tool_call_id"]
          ),
          name: requiredNonEmptyString(eventName, "data.name", data["name"]),
          args: requiredField(eventName, data, "args"),
          ...(parentToolCallId === undefined ? {} : { parent_tool_call_id: parentToolCallId }),
          ...(replayArgs.present ? { replay_args: replayArgs.value } : {}),
          ...(delegation === undefined ? {} : { delegation }),
          ...(derivedFromUntrusted === undefined
            ? {}
            : { derived_from_untrusted: derivedFromUntrusted }),
          ...(taintSources === undefined ? {} : { taint_sources: taintSources }),
          ...(vendorConfirmation === undefined ? {} : { vendor_confirmation: vendorConfirmation }),
        },
      }
    }
    case "workflow.state": {
      const outputExcerpt = optionalNullableString(eventName, data, "output_excerpt")
      const errorExcerpt = optionalNullableString(eventName, data, "error_excerpt")
      return {
        event: "workflow.state",
        data: {
          ...envelope,
          tool_call_id: requiredNonEmptyString(
            eventName,
            "data.tool_call_id",
            data["tool_call_id"]
          ),
          state: requiredEnum(
            eventName,
            "data.state",
            data["state"],
            WORKFLOW_STATES,
            "a supported workflow state"
          ),
          ...(outputExcerpt === undefined ? {} : { output_excerpt: outputExcerpt }),
          ...(errorExcerpt === undefined ? {} : { error_excerpt: errorExcerpt }),
        },
      }
    }
    case "progress.review":
      return {
        event: "progress.review",
        data: {
          ...envelope,
          review_id: requiredNonEmptyString(eventName, "data.review_id", data["review_id"]),
          verdict: requiredEnum(
            eventName,
            "data.verdict",
            data["verdict"],
            PROGRESS_REVIEW_VERDICTS,
            "a supported progress review verdict"
          ),
          reason: requiredString(eventName, "data.reason", data["reason"]),
          steer_text: optionalNullableString(eventName, data, "steer_text") ?? null,
          review_number: requiredPositiveInteger(
            eventName,
            "data.review_number",
            data["review_number"]
          ),
        },
      }
    case "error":
      return {
        event: "error",
        data: {
          ...envelope,
          code: requiredNonEmptyString(eventName, "data.code", data["code"]),
          message: requiredString(eventName, "data.message", data["message"]),
        },
      }
    case "done":
      return {
        event: "done",
        data: {
          ...envelope,
          status: requiredAgentRunStatus(eventName, "data.status", data["status"]),
        },
      }
  }
}

function optionalTaintSources(eventName: StreamEventName, data: Record<string, unknown>) {
  if (!("taint_sources" in data)) {
    return undefined
  }
  const value = data["taint_sources"]
  if (value === null) {
    return undefined
  }
  if (!Array.isArray(value)) {
    invalidField(eventName, "data.taint_sources", "must be an array")
  }
  return value.map((source, index) => {
    if (!isRecord(source)) {
      invalidField(eventName, `data.taint_sources[${String(index)}]`, "must be an object")
    }
    return {
      source_kind: requiredNonEmptyString(
        eventName,
        `data.taint_sources[${String(index)}].source_kind`,
        source["source_kind"]
      ),
      source_ref: requiredNonEmptyString(
        eventName,
        `data.taint_sources[${String(index)}].source_ref`,
        source["source_ref"]
      ),
    }
  })
}

function optionalVendorConfirmation(
  eventName: StreamEventName,
  data: Record<string, unknown>
): VendorConfirmation | undefined {
  const value = data["vendor_confirmation"]
  if (value === undefined || value === null) return undefined
  const field = "data.vendor_confirmation"
  if (!isRecord(value)) invalidField(eventName, field, "must be an object")
  const choices = value["choices"]
  if (!Array.isArray(choices) || choices.length === 0) {
    invalidField(eventName, `${field}.choices`, "must be a non-empty array")
  }
  return {
    provider_key: requiredNonEmptyString(eventName, `${field}.provider_key`, value["provider_key"]),
    title: requiredNonEmptyString(eventName, `${field}.title`, value["title"]),
    message: requiredString(eventName, `${field}.message`, value["message"]),
    choices: choices.map((choice, index) => {
      const path = `${field}.choices[${String(index)}]`
      if (!isRecord(choice)) invalidField(eventName, path, "must be an object")
      return {
        value: requiredNonEmptyString(eventName, `${path}.value`, choice["value"]),
        label: requiredNonEmptyString(eventName, `${path}.label`, choice["label"]),
        declines: optionalNullableBoolean(eventName, choice, "declines") === true,
        saves_approval: optionalNullableBoolean(eventName, choice, "saves_approval") === true,
      }
    }),
  }
}

function parseEnvelope(eventName: StreamEventName, data: Record<string, unknown>): StreamEnvelope {
  return {
    run_id: requiredNonEmptyString(eventName, "data.run_id", data["run_id"]),
    conversation_id: requiredNonEmptyString(
      eventName,
      "data.conversation_id",
      data["conversation_id"]
    ),
    seq: requiredPositiveInteger(eventName, "data.seq", data["seq"]),
    ...optionalIdentity(eventName, data),
  }
}

function parseConversation(eventName: StreamEventName, value: unknown): Conversation {
  const field = "data.conversation"
  const conversation = requiredRecord(eventName, field, value)

  const capabilities =
    conversation["capabilities"] === undefined
      ? null
      : requiredRecord(eventName, `${field}.capabilities`, conversation["capabilities"])
  return {
    access: "owner",
    visibility:
      conversation["visibility"] === undefined
        ? "private"
        : requiredEnum(
            eventName,
            `${field}.visibility`,
            conversation["visibility"],
            new Set(["private", "workspace"] as const),
            "a supported visibility"
          ),
    owner_name: optionalNullableString(eventName, conversation, "owner_name") ?? null,
    ...(capabilities
      ? {
          capabilities: {
            can_reply: requiredBoolean(
              eventName,
              `${field}.capabilities.can_reply`,
              capabilities["can_reply"]
            ),
            can_manage_sharing: requiredBoolean(
              eventName,
              `${field}.capabilities.can_manage_sharing`,
              capabilities["can_manage_sharing"]
            ),
            can_stop_sharing: requiredBoolean(
              eventName,
              `${field}.capabilities.can_stop_sharing`,
              capabilities["can_stop_sharing"]
            ),
          },
        }
      : {}),
    id: requiredNonEmptyString(eventName, `${field}.id`, conversation["id"]),
    user_id: requiredNonEmptyString(eventName, `${field}.user_id`, conversation["user_id"]),
    workspace_id: requiredNonEmptyString(
      eventName,
      `${field}.workspace_id`,
      conversation["workspace_id"]
    ),
    created_by: requiredNonEmptyString(
      eventName,
      `${field}.created_by`,
      conversation["created_by"]
    ),
    title: requiredNullableString(eventName, `${field}.title`, conversation["title"]),
    description: requiredNullableString(
      eventName,
      `${field}.description`,
      conversation["description"]
    ),
    status: requiredNonEmptyString(eventName, `${field}.status`, conversation["status"]),
    metadata: requiredNullableRecord(eventName, `${field}.metadata`, conversation["metadata"]),
    unread: requiredBoolean(eventName, `${field}.unread`, conversation["unread"]),
    source: requiredEnum(
      eventName,
      `${field}.source`,
      conversation["source"],
      CONVERSATION_SOURCES,
      "a supported conversation source"
    ),
    last_message_at: requiredNullableString(
      eventName,
      `${field}.last_message_at`,
      conversation["last_message_at"]
    ),
    active_agent_id: requiredNullableString(
      eventName,
      `${field}.active_agent_id`,
      conversation["active_agent_id"]
    ),
    agent_slug: requiredNullableString(
      eventName,
      `${field}.agent_slug`,
      conversation["agent_slug"]
    ),
    agent_name: optionalNullableString(eventName, conversation, "agent_name") ?? null,
    active_run_id: optionalNullableString(eventName, conversation, "active_run_id") ?? null,
    active_run_status:
      optionalNullableAgentRunStatus(eventName, conversation, "active_run_status") ?? null,
    needs_approval: optionalBoolean(eventName, conversation, "needs_approval") ?? false,
    created_at: requiredNonEmptyString(
      eventName,
      `${field}.created_at`,
      conversation["created_at"]
    ),
    updated_at: requiredNonEmptyString(
      eventName,
      `${field}.updated_at`,
      conversation["updated_at"]
    ),
  }
}

function parseDelegation(eventName: StreamEventName, value: unknown): PendingDelegatedApproval {
  const field = "data.delegation"
  const delegation = requiredRecord(eventName, field, value)
  return {
    parent_tool_call_id: requiredNonEmptyString(
      eventName,
      `${field}.parent_tool_call_id`,
      delegation["parent_tool_call_id"]
    ),
    parent_tool_name: requiredNonEmptyString(
      eventName,
      `${field}.parent_tool_name`,
      delegation["parent_tool_name"]
    ),
    child_agent_id: requiredNonEmptyString(
      eventName,
      `${field}.child_agent_id`,
      delegation["child_agent_id"]
    ),
    child_agent_name: requiredNonEmptyString(
      eventName,
      `${field}.child_agent_name`,
      delegation["child_agent_name"]
    ),
    child_conversation_id: requiredNonEmptyString(
      eventName,
      `${field}.child_conversation_id`,
      delegation["child_conversation_id"]
    ),
    child_run_id: requiredNonEmptyString(
      eventName,
      `${field}.child_run_id`,
      delegation["child_run_id"]
    ),
    pending_approval_count: requiredNonNegativeInteger(
      eventName,
      `${field}.pending_approval_count`,
      delegation["pending_approval_count"]
    ),
  }
}

function requiredRecord(
  eventName: StreamEventName,
  field: string,
  value: unknown
): Record<string, unknown> {
  if (!isRecord(value)) {
    invalidField(eventName, field, "must be a JSON object")
  }
  return value
}

function requiredNullableRecord(
  eventName: StreamEventName,
  field: string,
  value: unknown
): Record<string, unknown> | null {
  if (value === null) {
    return null
  }
  return requiredRecord(eventName, field, value)
}

function requiredString(eventName: StreamEventName, field: string, value: unknown): string {
  if (typeof value !== "string") {
    invalidField(eventName, field, "must be a string")
  }
  return value
}

function requiredNonEmptyString(eventName: StreamEventName, field: string, value: unknown): string {
  const parsed = requiredString(eventName, field, value)
  if (parsed.length === 0) {
    invalidField(eventName, field, "must be a non-empty string")
  }
  return parsed
}

function requiredNullableString(
  eventName: StreamEventName,
  field: string,
  value: unknown
): string | null {
  if (value === null) {
    return null
  }
  return requiredString(eventName, field, value)
}

function requiredNullableNonEmptyString(
  eventName: StreamEventName,
  field: string,
  value: unknown
): string | null {
  if (value === null) {
    return null
  }
  return requiredNonEmptyString(eventName, field, value)
}

function requiredBoolean(eventName: StreamEventName, field: string, value: unknown): boolean {
  if (typeof value !== "boolean") {
    invalidField(eventName, field, "must be a boolean")
  }
  return value
}

function requiredPositiveInteger(
  eventName: StreamEventName,
  field: string,
  value: unknown
): number {
  if (!isPositiveInteger(value)) {
    invalidField(eventName, field, "must be a positive integer")
  }
  return value
}

function requiredNonNegativeInteger(
  eventName: StreamEventName,
  field: string,
  value: unknown
): number {
  if (!isNonNegativeInteger(value)) {
    invalidField(eventName, field, "must be a non-negative integer")
  }
  return value
}

function requiredEnum<T extends string>(
  eventName: StreamEventName,
  field: string,
  value: unknown,
  values: ReadonlySet<T>,
  expectation: string
): T {
  if (!isOneOf(values, value)) {
    invalidField(eventName, field, `must be ${expectation}`)
  }
  return value
}

function requiredLiteral<const Value extends string>(
  eventName: StreamEventName,
  field: string,
  value: unknown,
  expected: Value
): Value {
  if (value !== expected) {
    invalidField(eventName, field, `must be "${expected}"`)
  }
  return expected
}

function requiredAgentRunStatus(
  eventName: StreamEventName,
  field: string,
  value: unknown
): AgentRunStatus {
  return requiredEnum(eventName, field, value, AGENT_RUN_STATUSES, "a supported run status")
}

function requiredStreamRunStatus(
  eventName: StreamEventName,
  field: string,
  value: unknown
): StreamRunStatus {
  return requiredEnum(eventName, field, value, STREAM_RUN_STATUSES, "a supported stream run status")
}

function requiredNullableAgentRunStatus(
  eventName: StreamEventName,
  field: string,
  value: unknown
): AgentRunStatus | null {
  return value === null ? null : requiredAgentRunStatus(eventName, field, value)
}

function optionalNullableAgentRunStatus(
  eventName: StreamEventName,
  record: Record<string, unknown>,
  key: string
): AgentRunStatus | null | undefined {
  if (!Object.hasOwn(record, key)) {
    return undefined
  }
  return requiredNullableAgentRunStatus(eventName, `data.conversation.${key}`, record[key])
}

function optionalBoolean(
  eventName: StreamEventName,
  record: Record<string, unknown>,
  key: string
): boolean | undefined {
  if (!Object.hasOwn(record, key)) {
    return undefined
  }
  return requiredBoolean(eventName, `data.conversation.${key}`, record[key])
}

function optionalNullableBoolean(
  eventName: StreamEventName,
  record: Record<string, unknown>,
  key: string
): boolean | undefined {
  if (!Object.hasOwn(record, key)) {
    return undefined
  }
  if (record[key] === null) {
    return undefined
  }
  return requiredBoolean(eventName, `data.${key}`, record[key])
}

function optionalNullableNonEmptyString(
  eventName: StreamEventName,
  record: Record<string, unknown>,
  key: string
): string | undefined {
  if (!Object.hasOwn(record, key)) {
    return undefined
  }
  if (record[key] === null) {
    return undefined
  }
  return requiredNonEmptyString(eventName, `data.${key}`, record[key])
}

function optionalNullableString(
  eventName: StreamEventName,
  record: Record<string, unknown>,
  key: string
): string | null | undefined {
  if (!Object.hasOwn(record, key)) {
    return undefined
  }
  return requiredNullableString(eventName, `data.${key}`, record[key])
}

function optionalNullableDelegation(
  eventName: StreamEventName,
  record: Record<string, unknown>
): PendingDelegatedApproval | null | undefined {
  if (!Object.hasOwn(record, "delegation")) {
    return undefined
  }
  return record["delegation"] === null ? null : parseDelegation(eventName, record["delegation"])
}

function requiredField(
  eventName: StreamEventName,
  record: Record<string, unknown>,
  key: string
): unknown {
  if (!Object.hasOwn(record, key)) {
    invalidField(eventName, `data.${key}`, "is required")
  }
  return record[key]
}

function optionalField(
  record: Record<string, unknown>,
  key: string
): { present: false } | { present: true; value: unknown } {
  return Object.hasOwn(record, key) ? { present: true, value: record[key] } : { present: false }
}

function invalidField(eventName: StreamEventName, field: string, expectation: string): never {
  throw new Error(`Invalid SSE event "${eventName}": field "${field}" ${expectation}.`)
}

function optionalIdentity(eventName: StreamEventName, data: Record<string, unknown>) {
  const result: { root_run_id?: string; owner_run_id?: string } = {}
  for (const key of ["root_run_id", "owner_run_id"] as const) {
    if (Object.hasOwn(data, key) && data[key] !== null) {
      result[key] = requiredNonEmptyString(eventName, `data.${key}`, data[key])
    }
  }
  return result
}
