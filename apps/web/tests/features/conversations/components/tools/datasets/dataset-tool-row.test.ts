// apps/web/tests/features/conversations/components/tools/datasets/dataset-tool-row.test.ts

import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it } from "vitest"

import { datasetToolResult } from "@/features/conversations/components/tools/datasets/dataset-tool-result"
import { DatasetToolRow } from "@/features/conversations/components/tools/datasets/dataset-tool-row"

const QUERY = {
  columns: ["campaign", "spend"],
  datasets_used: ["meta_ads"],
  row_count: 200,
  rows: [{ campaign: "<b>Brand</b>", spend: 995.25 }],
  truncated: true,
}

describe("dataset tool cards", () => {
  it("shows File text from a failed account and a sample row as plain text", () => {
    const html = renderToStaticMarkup(
      createElement(DatasetToolRow, {
        activity: {
          args: null,
          id: "tool-1",
          kind: "result",
          name: "load_dataset",
          result: {
            alias: "targets",
            column_count: 1,
            columns: [{ name: "note", type: "VARCHAR" }],
            errors: [{ display_name: "Acme", error_message: "<img src=x>" }],
            file_name: "targets.json",
            row_count: 1,
            sample_rows: [{ note: { nested: "<b>value</b>" } }],
            size_bytes: 10,
            uncalculated_count: 0,
          },
          status: "completed",
        },
        defaultOpen: true,
      })
    )

    expect(html).toContain("Acme: &lt;img src=x&gt;")
    expect(html).toContain("&lt;b&gt;value&lt;/b&gt;")
  })

  it("reads a query result the transcript cut to its first rows", () => {
    const parsed = datasetToolResult("query_datasets", {
      data: QUERY,
      lists: { rows: { shown: 1, total: 200 } },
      preview: true,
    })

    expect(parsed).toMatchObject({ rowCount: 200, rows: QUERY.rows, truncated: true })
    expect(parsed).toHaveProperty("preview.lists", [{ path: "rows", shown: 1, total: 200 }])
  })

  it("leaves the column count unknown when the list withholds untrusted names", () => {
    const parsed = datasetToolResult("list_datasets", {
      datasets: [
        {
          alias: "targets",
          columns: null,
          row_count: 2,
          size_bytes: 10,
          incomplete: true,
          tool_name: "load_dataset",
        },
      ],
    })

    expect(parsed).toMatchObject({
      datasets: [{ columnCount: null, incomplete: true, name: "targets" }],
    })
  })

  it("names the service a saved report came from", () => {
    const html = renderToStaticMarkup(
      createElement(DatasetToolRow, {
        activity: {
          args: null,
          id: "tool-1",
          kind: "result",
          name: "list_datasets",
          result: {
            datasets: [
              {
                alias: "report",
                columns: [],
                row_count: 2,
                size_bytes: 10,
                tool_name: "google_ads_run_report",
              },
            ],
          },
          status: "completed",
        },
        defaultOpen: true,
      })
    )

    expect(html).toContain(">Google Ads<")
  })
})
