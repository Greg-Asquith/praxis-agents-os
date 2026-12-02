// apps/web/tests/features/conversations/components/conversation/new-conversation-context.test.ts

import { describe, expect, it } from "vitest"

import { newConversationActiveContext } from "@/features/conversations/components/conversation/new-conversation-context"
import type { DefaultContextRead } from "@/features/integrations/types"

const mailbox = { integration_resource_id: "resource-1", type: "resource" } as const

const defaultContext: DefaultContextRead = {
  member_targets: null,
  missing_provider_keys: [],
  resolved: { entries: [], targets: [mailbox], unavailable: [] },
  source: "workspace",
  stale_targets: [],
  targets: [{ provider_key: "gmail", type: "personal_provider" }],
}

describe("newConversationActiveContext", () => {
  it("sends the loaded default, an explicit empty list, or null before the default loads", () => {
    expect(newConversationActiveContext(null, "workspace-1", defaultContext)).toEqual({
      targets: [mailbox],
    })
    expect(
      newConversationActiveContext(
        { targets: [], workspaceId: "workspace-1" },
        "workspace-1",
        defaultContext
      )
    ).toEqual({ targets: [] })
    expect(newConversationActiveContext(null, "workspace-1", undefined)).toBeNull()
  })

  it("ignores a selection made in another workspace", () => {
    expect(
      newConversationActiveContext(
        { targets: [], workspaceId: "workspace-1" },
        "workspace-2",
        undefined
      )
    ).toBeNull()
  })
})
