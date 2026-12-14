// apps/web/tests/integrations/google_drive/sheets-presenters.test.ts

import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { beforeAll, describe, expect, it } from "vitest"

import { renderCustomToolCallRow } from "@/features/conversations/components/tool-rows/tool-call-row-registry"
import { loadIntegrationUiModules } from "@/integrations/registry"

const node = (content: string) => ({
  node: "praxis_untrusted",
  source_kind: "google_sheets_spreadsheet",
  source_ref: "sheet1",
  content,
})

function render(name: string, data: unknown) {
  const row = renderCustomToolCallRow({
    activity: {
      id: "call",
      kind: "result",
      name,
      status: "completed",
      result: {
        results: [
          {
            provider_key: "google_drive",
            external_id: "dana@example.com",
            display_name: "dana@example.com",
            status: "success",
            data,
          },
        ],
      },
    },
    compact: false,
    defaultOpen: true,
    live: false,
    providerKey: "google_drive",
    ui: null,
  })
  return renderToStaticMarkup(createElement("div", null, row))
}

describe("Google Sheets presenters", () => {
  beforeAll(async () => {
    await loadIntegrationUiModules(["google_drive"])
  })

  it("shows a range's cells as text and where the rest starts", () => {
    const html = render("google_drive_read_spreadsheet_range", {
      spreadsheet_id: "sheet1",
      web_url: "https://docs.google.com/spreadsheets/d/sheet1/edit",
      range: node("Data!A1:B2"),
      columns: ["A", "B"],
      rows: [{ row: 1, A: node("Client"), B: "£1,204.50" }],
      row_count: 1,
      cell_count: 2,
      truncated: true,
      next_range: node("Data!A3:B1000"),
    })
    expect(html).toContain("Client")
    expect(html).toContain("Data!A3:B1000")
    expect(html).not.toMatch(/praxis_untrusted|source_ref/)
  })

  it("lists a spreadsheet's sheets", () => {
    const html = render("google_drive_get_spreadsheet", {
      spreadsheet_id: "sheet1",
      title: node("Budget"),
      locale: "en_GB",
      time_zone: "Europe/London",
      web_url: "https://docs.google.com/spreadsheets/d/sheet1/edit",
      sheets: [
        {
          sheet_id: 0,
          title: node("Summary"),
          index: 0,
          kind: "grid",
          row_count: 1000,
          column_count: 26,
          frozen_rows: 1,
          hidden: false,
          linked: true,
        },
      ],
      sheets_truncated: false,
      named_ranges: [],
      named_ranges_truncated: false,
    })
    expect(html).toContain("Summary")
    expect(html).not.toMatch(/praxis_untrusted|source_ref/)
  })
})
