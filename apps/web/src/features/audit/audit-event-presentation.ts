// apps/web/src/features/audit/audit-event-presentation.ts

import type { AuditEvent } from "@/features/audit/types"
import { titleCaseToken } from "@/lib/format"

export const SYSTEM_APP_LABEL = "System"

type AuditOutcomeTone = "success" | "destructive" | "warning" | "secondary"

export type AuditEventPresentation = {
  app: string
  isAgent: boolean
  outcome: string
  outcomeTone: AuditOutcomeTone
  startedBy: string | null
  what: string
  who: string
  whoDetail: string
}

export type AuditPresentationContext = {
  // Integration provider key to display name. Other providers show as the system.
  appNames: ReadonlyMap<string, string>
  memberNames: ReadonlyMap<string, string>
  toolLabelFor: (toolName: string) => string
}

const PAST_TENSE_ACTIONS: Record<string, string> = {
  cancel: "Cancelled",
  create: "Created",
  delete: "Deleted",
  disable: "Turned Off",
  enable: "Turned On",
  execute: "Ran",
  read: "Viewed",
  update: "Updated",
}

const RESOURCE_LABELS: Record<string, string> = {
  active_context_selection: "Active Context",
  agent_schedule: "Schedule",
  agent_schedule_run: "Scheduled Run",
  integration_connection: "Connection",
  integration_credential: "Connection Credentials",
  integration_resource: "Connected Account",
  kb_document: "Knowledge Base Document",
  kb_synced_container: "Knowledge Base Source",
  memory_dream_run: "Memory Update",
  secret_reference: "Saved Secret",
  user_auth: "Sign-In Settings",
  workspace_membership: "Member",
}

export function presentAuditEvent(
  event: AuditEvent,
  context: AuditPresentationContext
): AuditEventPresentation {
  return {
    ...presentActor(event, context),
    ...presentOutcome(event),
    app:
      (event.tool_provider ? context.appNames.get(event.tool_provider) : undefined) ??
      SYSTEM_APP_LABEL,
    what: presentAction(event, context),
  }
}

function presentActor(event: AuditEvent, context: AuditPresentationContext) {
  // Tool calls record the run's user as the actor, but an agent made them.
  if (event.resource_type === "tool_call" || event.actor_type === "agent") {
    const agentName = event.details["agent_name"]
    const isToolCall = event.resource_type === "tool_call"
    // Writers store a name or an email, so the member list decides how a person is shown.
    const startedBy =
      context.memberNames.get(event.requested_by_user_id ?? "") ??
      (isToolCall ? event.actor_display : null)
    return {
      isAgent: true,
      startedBy,
      who:
        (isToolCall && typeof agentName === "string" ? agentName : null) ??
        (isToolCall ? null : event.actor_display) ??
        "Agent",
      whoDetail: startedBy ? `Agent · for ${startedBy}` : "Agent",
    }
  }
  if (event.actor_type === "user") {
    return {
      isAgent: false,
      startedBy: null,
      who:
        context.memberNames.get(event.actor_user_id ?? "") ??
        event.actor_display ??
        "Unknown Person",
      whoDetail: "Person",
    }
  }
  return { isAgent: false, startedBy: null, who: SYSTEM_APP_LABEL, whoDetail: "Automatic" }
}

function presentAction(event: AuditEvent, context: AuditPresentationContext) {
  if (event.tool_name) {
    const label = context.toolLabelFor(event.tool_name)
    return label === event.tool_name ? titleCaseToken(label, label) : label
  }
  // Writers without their own summary store "actor action target: status".
  if (!event.summary.endsWith(`: ${event.status}`)) {
    return event.summary
  }
  const action = PAST_TENSE_ACTIONS[event.action] ?? titleCaseToken(event.action, event.action)
  const resource =
    RESOURCE_LABELS[event.resource_type] ?? titleCaseToken(event.resource_type, event.resource_type)
  return `${action} ${resource}`
}

function presentOutcome(event: AuditEvent): { outcome: string; outcomeTone: AuditOutcomeTone } {
  switch (event.status) {
    case "success":
      return { outcome: "Done", outcomeTone: "success" }
    case "failure":
      return { outcome: "Failed", outcomeTone: "destructive" }
    case "denied":
      // A person declining is a choice, not a fault, so it reads as a warning.
      return event.details["outcome"] === "denied_approval"
        ? { outcome: "Declined", outcomeTone: "warning" }
        : { outcome: "Blocked", outcomeTone: "destructive" }
    case "unverified":
      return { outcome: "Not Confirmed", outcomeTone: "warning" }
    case "partial":
      return { outcome: "Partly Done", outcomeTone: "warning" }
    case "pending":
      return { outcome: "Waiting", outcomeTone: "secondary" }
    default:
      return { outcome: titleCaseToken(event.status, event.status), outcomeTone: "secondary" }
  }
}
