// apps/web/tests/integrations/microsoft_teams/presenters.test.ts

import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { beforeAll, describe, expect, it } from "vitest"

import { renderCustomToolCallRow } from "@/features/conversations/components/tool-rows/tool-call-row-registry"
import { parseTranscript } from "@/integrations/microsoft_teams/lib/transcript"
import { loadIntegrationUiModules } from "@/integrations/registry"

const node = (content: string, kind = "teams_transcript") => ({
  node: "praxis_untrusted",
  source_kind: kind,
  source_ref: "event",
  content,
})

function transcript(markdown: string, values: Record<string, unknown> = {}) {
  const bytes = new TextEncoder().encode(markdown).length
  return {
    subject: node("Weekly planning", "teams_meeting"),
    start: "2026-11-16T09:00:00Z",
    end: "2026-11-16T09:30:00Z",
    sessions: ["2026-11-16T09:02:00Z"],
    speaker_names: true,
    outcome: "transcript",
    detail: null,
    markdown: node(markdown),
    offset: 0,
    end_offset: bytes,
    total_bytes: bytes,
    truncated: false,
    hint: null,
    ...values,
  }
}

describe("Microsoft Teams transcript card", () => {
  beforeAll(async () => {
    await loadIntegrationUiModules(["microsoft_teams"])
  })

  it("renders speaker turns under a session heading without provenance fields", () => {
    const row = renderCustomToolCallRow({
      activity: {
        id: "call",
        kind: "result",
        name: "microsoft_teams_read_transcript",
        args: {},
        status: "completed",
        result: {
          results: [
            {
              provider_key: "microsoft_teams",
              external_id: "account",
              display_name: "dana@example.com",
              status: "success",
              data: transcript(
                "## Session started 2026-11-16 09:02 UTC\n[00:00:01] Dana Example: <b>Budget</b> is agreed."
              ),
            },
          ],
        },
      },
      compact: false,
      defaultOpen: true,
      live: false,
      providerKey: "microsoft_teams",
      ui: null,
    })
    const html = renderToStaticMarkup(createElement("div", null, row))
    expect(html).toContain("Session started 2026-11-16 09:02 UTC")
    expect(html).toContain("&lt;b&gt;Budget&lt;/b&gt; is agreed.")
    expect(html).not.toMatch(/praxis_untrusted|source_ref/)
  })

  it("splits a speaker from the text only when the transcript has speaker names", () => {
    const line = "[00:00:01] Note: budget is agreed."
    expect(parseTranscript(transcript(line))?.lines).toEqual([
      { kind: "turn", speaker: "Note", text: "budget is agreed.", timestamp: "00:00:01" },
    ])
    expect(parseTranscript(transcript(line, { speaker_names: false }))?.lines).toEqual([
      { kind: "turn", speaker: null, text: "Note: budget is agreed.", timestamp: "00:00:01" },
    ])
  })
})
