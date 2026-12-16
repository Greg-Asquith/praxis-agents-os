// apps/web/tests/features/conversations/stream/use-agent-stream.test.ts

import { describe, expect, it } from "vitest"

import { blocksNewStream } from "@/features/conversations/stream/use-agent-stream"

describe("blocksNewStream", () => {
  it("lets a turn in another conversation replace the running stream", () => {
    expect(blocksNewStream({ conversationId: "a", status: "running" }, "b")).toBe(false)
  })

  it("blocks a second stream for the same conversation", () => {
    expect(blocksNewStream({ conversationId: "a", status: "running" }, "a")).toBe(true)
  })

  it("blocks while a new conversation is still being created", () => {
    expect(blocksNewStream({ conversationId: null, status: "pending" }, "b")).toBe(true)
  })
})
