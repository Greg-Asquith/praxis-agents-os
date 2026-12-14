// apps/web/tests/features/conversations/components/tool-rows/vendor-confirmation-block.test.ts

import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it } from "vitest"

import { DEFAULT_APPROVAL_DECISION } from "@/features/conversations/approval-decisions"
import { VendorConfirmationBlock } from "@/features/conversations/components/tool-rows/vendor-confirmation-block"

describe("VendorConfirmationBlock", () => {
  it("offers the provider's choices and shows its links as text", () => {
    const html = renderToStaticMarkup(
      createElement(VendorConfirmationBlock, {
        activityId: "call-1",
        confirmation: {
          provider_key: "google_calendar",
          title: "Allow Praxis to use Create Event?",
          message: "Guests: **Sam** https://contacts.google.com/sam",
          choices: [
            { value: "ALLOW_ONCE", label: "Allow once", declines: false, saves_approval: false },
            {
              value: "ALLOW_TOOL_ALWAYS",
              label: "Always allow this tool",
              declines: false,
              saves_approval: true,
            },
            { value: "DENY_ONCE", label: "Don't allow", declines: true, saves_approval: false },
          ],
        },
        controls: {
          decision: DEFAULT_APPROVAL_DECISION,
          error: null,
          onDecisionChange: () => undefined,
          onRetry: () => undefined,
          pendingCount: 1,
          submitting: false,
        },
        fields: [{ key: "summary", label: "Title", value: "Planning", format: "text" }],
        iconToken: null,
        title: "Create Event",
      })
    )

    expect(html.match(/<button/g)).toHaveLength(3)
    expect(html).toContain("Planning")
    expect(html).toContain("https://contacts.google.com/sam</span>")
    expect(html).not.toContain("href=")
  })
})
