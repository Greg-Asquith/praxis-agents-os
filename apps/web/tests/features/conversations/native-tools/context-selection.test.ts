// apps/web/tests/features/conversations/native-tools/context-selection.test.ts

import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it } from "vitest"

import {
  AvailableContextRow,
  SelectedContextRow,
} from "@/features/conversations/components/tools/runtime/context-selection-row"
import {
  availableContextResult,
  selectedContextResult,
} from "@/features/conversations/native-tools/context-selection"

const account = {
  id: "resource-1",
  name: "me@example.com",
  provider: "outlook_mail",
  provider_name: "Outlook",
  connection: "Outlook",
  personal: true,
  read_only: false,
}
const selected = { accounts: [account], groups: [], unavailable: [] }
const available = {
  accounts: [{ ...account, selected: true }],
  total_accounts: 60,
  groups: [{ id: "group-1", name: "Acme", accounts: ["Acme Ads"], selected: false }],
  total_groups: 1,
}

describe("context selection results", () => {
  it("counts everything that matched, not only the rows listed", () => {
    const result = availableContextResult(available)
    expect(result).toMatchObject({ totalAccounts: 60, totalGroups: 1 })
    expect(result?.accounts[0]).toMatchObject({ isPersonal: true, isSelected: true })
  })

  it("rejects an error message and a malformed account", () => {
    expect(selectedContextResult("Gmail already has an account selected.")).toBeNull()
    expect(selectedContextResult({ ...selected, accounts: [{ name: "Acme" }] })).toBeNull()
    expect(availableContextResult({ ...available, total_accounts: "60" })).toBeNull()
  })

  it("renders both cards", () => {
    const selectedResult = selectedContextResult({ ...selected, unavailable: [account] })
    const availableResult = availableContextResult(available)
    if (!selectedResult || !availableResult) throw new Error("The results should parse.")
    const html = renderToStaticMarkup(
      createElement(
        "div",
        null,
        createElement(SelectedContextRow, { defaultOpen: true, result: selectedResult }),
        createElement(AvailableContextRow, {
          defaultOpen: true,
          filters: [],
          result: availableResult,
        })
      )
    )
    expect(html).toContain("me@example.com")
    expect(html).toContain("Context Group")
  })
})
