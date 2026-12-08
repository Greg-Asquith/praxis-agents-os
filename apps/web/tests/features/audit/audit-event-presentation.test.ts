// apps/web/tests/features/audit/audit-event-presentation.test.ts

import { describe, expect, it } from "vitest"

import {
  presentAuditEvent,
  type AuditPresentationContext,
} from "@/features/audit/audit-event-presentation"
import type { AuditEvent } from "@/features/audit/types"

const context: AuditPresentationContext = {
  appNames: new Map([["google_ads", "Google Ads"]]),
  memberNames: new Map([["user-1", "Dana Example"]]),
  toolLabelFor: (name) =>
    name === "google_ads_add_negative_keywords" ? "Add Negative Keywords" : name,
}

function auditEvent(overrides: Partial<AuditEvent>): AuditEvent {
  return {
    id: "event-1",
    detail_event_id: "event-1",
    workspace_id: "workspace-1",
    occurred_at: "2026-01-15T12:00:00Z",
    action: "update",
    resource_type: "agent",
    resource_id: "agent-1",
    status: "success",
    summary: "Dana Example update agent agent-1: success",
    tool_name: null,
    tool_provider: null,
    actor_type: "user",
    actor_id: "user-1",
    actor_user_id: "user-1",
    actor_display: "Dana Example",
    requested_by_user_id: "user-1",
    details: {},
    request_id: null,
    ip_address: null,
    user_agent: null,
    created_at: "2026-01-15T12:00:00Z",
    ...overrides,
  }
}

describe("audit event presentation", () => {
  it("attributes a tool call to the agent and names who it worked for", () => {
    const view = presentAuditEvent(
      auditEvent({
        action: "execute",
        resource_type: "tool_call",
        status: "denied",
        tool_name: "google_ads_add_negative_keywords",
        tool_provider: "google_ads",
        details: { agent_name: "Ads Agent", outcome: "denied_approval" },
      }),
      context
    )

    expect(view).toMatchObject({
      app: "Google Ads",
      outcome: "Declined",
      what: "Add Negative Keywords",
      who: "Ads Agent",
      whoDetail: "Agent · for Dana Example",
    })
  })

  it("files built-in tool providers under the system, never a product name", () => {
    const view = presentAuditEvent(
      auditEvent({ resource_type: "tool_call", tool_name: "build_chart", tool_provider: "core" }),
      context
    )

    expect(view.app).toBe("System")
    expect(view.what).toBe("Build Chart")
  })

  it("rewrites generated summaries but keeps a writer's own wording", () => {
    const view = presentAuditEvent(auditEvent({ actor_display: "dana@example.com" }), context)
    expect(view.what).toBe("Updated Agent")
    expect(view.who).toBe("Dana Example")
    expect(
      presentAuditEvent(auditEvent({ summary: "Shared the report with the sandbox" }), context).what
    ).toBe("Shared the report with the sandbox")
  })
})
