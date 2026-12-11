// apps/web/tests/components/editor/markdown-editor.test.ts
// @vitest-environment jsdom

import { act, createElement } from "react"
import { createRoot, type Root } from "react-dom/client"
import { afterEach, beforeAll, expect, it, vi } from "vitest"

import { MarkdownEditorContent } from "@/components/editor/markdown-editor-content"

// A skill the way people write them: prompt tags around steps, a table, and a
// fenced code block with its language. The table is padded as MDXEditor
// writes it, so the output can be compared exactly.
const SKILL = [
  "## Monthly reporting",
  "",
  "<instructions>",
  "",
  "- Pull last month for every campaign.",
  "- Write the summary for <client> in plain language.",
  "",
  "</instructions>",
  "",
  "| Section | Source       |",
  "| ------- | ------------ |",
  "| Summary | All accounts |",
  "",
  "```sql",
  "SELECT campaign FROM campaign_monthly",
  "```",
].join("\n")

let root: Root | null = null

beforeAll(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe = vi.fn()
      unobserve = vi.fn()
      disconnect = vi.fn()
    }
  )
})

afterEach(() => {
  act(() => root?.unmount())
  root = null
  document.body.innerHTML = ""
})

async function mountEditor() {
  const host = document.createElement("div")
  document.body.append(host)
  const onChange = vi.fn<(value: string) => void>()
  root = createRoot(host)
  await act(async () => {
    root?.render(
      createElement(MarkdownEditorContent, { label: "Instructions", onChange, value: SKILL })
    )
    await new Promise((resolve) => setTimeout(resolve, 50))
  })
  return { host, onChange }
}

it("loads a skill without an edit and shows prompt tags as text", async () => {
  const { host, onChange } = await mountEditor()

  expect(onChange).not.toHaveBeenCalled()
  const tags = Array.from(host.querySelectorAll("[data-raw-html]"), (node) => node.textContent)
  expect(tags).toEqual(["<instructions>", "<client>", "</instructions>"])
  expect(host.querySelector("instructions, client")).toBeNull()
})

it("keeps prompt tags, tables, and code blocks when a person edits", async () => {
  const { host, onChange } = await mountEditor()
  const code = host.querySelector<HTMLTextAreaElement>('textarea[aria-label="Code"]')
  if (!code) throw new Error("No code block editor")

  await act(async () => {
    // The prototype setter, so React sees the value change as typing would.
    Reflect.set(
      HTMLTextAreaElement.prototype,
      "value",
      "SELECT campaign, cost FROM campaign_monthly",
      code
    )
    code.dispatchEvent(new Event("input", { bubbles: true }))
    await new Promise((resolve) => setTimeout(resolve, 50))
  })

  expect(onChange).toHaveBeenLastCalledWith(
    SKILL.replace("SELECT campaign FROM", "SELECT campaign, cost FROM")
  )
})
