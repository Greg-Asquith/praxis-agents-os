// apps/web/tests/lib/frame-messages.test.ts
// @vitest-environment jsdom

import { describe, expect, it } from "vitest"

import { readFrameMessage, readParentMessage } from "@/lib/frame-messages"

function childWindow(): Window {
  const frame = document.createElement("iframe")
  document.body.append(frame)
  if (!frame.contentWindow) throw new Error("The test frame has no window")
  return frame.contentWindow
}

function message(source: Window, data: unknown) {
  return new MessageEvent("message", { data, source })
}

describe("email frame messages", () => {
  it("accepts an edit only from the card's own frame on the card's channel", () => {
    const frame = childWindow()
    const other = childWindow()
    const change = { type: "change", channel: "card-1", html: "<p>Hi</p>" }

    expect(readFrameMessage(message(frame, change), frame, "card-1")).toEqual({
      type: "change",
      html: "<p>Hi</p>",
    })
    expect(readFrameMessage(message(other, change), frame, "card-1")).toBeNull()
    expect(readFrameMessage(message(frame, change), frame, "card-2")).toBeNull()
  })

  it("lets the first load fix the frame's channel and ignores other senders", () => {
    const parent = childWindow()
    const stranger = childWindow()
    const load = { type: "load", channel: "card-1", html: "<p>Hi</p>" }
    const bold = { type: "command", channel: "card-1", command: { name: "bold" } }

    expect(readParentMessage(message(parent, bold), parent, null)).toBeNull()
    expect(readParentMessage(message(parent, load), parent, null)?.type).toBe("load")
    expect(readParentMessage(message(stranger, bold), parent, "card-1")).toBeNull()
    expect(
      readParentMessage(message(parent, { ...load, channel: "card-2" }), parent, "card-1")
    ).toBeNull()
    expect(readParentMessage(message(parent, bold), parent, "card-1")).toEqual({
      type: "command",
      channel: "card-1",
      command: { name: "bold" },
    })
  })
})
