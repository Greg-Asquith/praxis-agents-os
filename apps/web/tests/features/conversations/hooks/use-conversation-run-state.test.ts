// apps/web/tests/features/conversations/hooks/use-conversation-run-state.test.ts

import { describe, expect, it } from "vitest"

import {
  shouldRenderConversationStream,
  transcriptHasSettledRun,
} from "@/features/conversations/hooks/use-conversation-run-state"
import type { AgentRun } from "@/features/conversations/types"

function runs(status: AgentRun["status"]): Record<string, AgentRun> {
  return {
    "run-1": {
      id: "run-1",
      conversation_id: "conversation-1",
      agent_id: "agent-1",
      workspace_id: "workspace-1",
      user_id: "user-1",
      parent_run_id: null,
      delegation_depth: 0,
      trigger: "interactive",
      status,
      model_name: null,
      started_at: null,
      completed_at: null,
      failed_at: null,
      lease_expires_at: null,
      error_code: null,
      error_message: null,
      outcome: null,
      completion_json: null,
      created_at: "2026-07-17T15:00:00Z",
      updated_at: "2026-07-17T15:00:00Z",
    },
  }
}

describe("conversation stream persistence handoff", () => {
  it("keeps an ended stream visible until a page read after the run ended replaces it", () => {
    const visible = (status: AgentRun["status"]) =>
      shouldRenderConversationStream({
        activeRun: null,
        conversationId: "conversation-1",
        savedRunSettled: transcriptHasSettledRun(runs(status), "run-1"),
        streamConversationId: "conversation-1",
        submittingApprovalRunId: null,
      })

    expect(visible("running")).toBe(true)
    expect(visible("failed")).toBe(false)
  })
})
