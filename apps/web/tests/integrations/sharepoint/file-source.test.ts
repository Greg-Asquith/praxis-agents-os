// apps/web/tests/integrations/sharepoint/file-source.test.ts
// @vitest-environment jsdom

import { act, createElement, type ReactNode, type MouseEvent } from "react"
import { createRoot } from "react-dom/client"
import { renderToStaticMarkup } from "react-dom/server"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { beforeEach, describe, expect, it, vi } from "vitest"

import type { ToolApprovalDecisionControls } from "@/components/tool-ui/approval-types"
import { ToolConversationContext } from "@/components/tool-ui/tool-conversation-context"
import { EntityFieldInput } from "@/components/tool-ui/entity-field-input"
import { Button } from "@/components/ui/button"
import { buildResumeDecisions } from "@/features/conversations/approval-decisions"
import type { ToolUiField } from "@/features/tools/types"
import { SharePointFileSource } from "@/integrations/sharepoint/components/file-source"
import {
  sharePointWriteFileArgs,
  sharePointUpdateFileArgs,
  validateSharePointWriteArgs,
} from "@/integrations/sharepoint/lib/write-args"
import { sharePointUpdateFilePresenter } from "@/integrations/sharepoint/presenters/update-file"
import { approvalIdentity } from "../../support/approvals"

vi.mock("@/components/ui/button", async (original) => {
  const module = await original<{ Button: typeof Button }>()
  return { ...module, Button: vi.fn(module.Button) }
})
vi.mock("@/components/tool-ui/entity-field-input", async (original) => {
  const module = await original<{ EntityFieldInput: typeof EntityFieldInput }>()
  return { ...module, EntityFieldInput: vi.fn(module.EntityFieldInput) }
})

const source = { version: 1, entity_kind: "file", entity_id: "private-file", label: "Report.xlsx" }
const details = {
  file_id: source.entity_id,
  name: "Report.xlsx",
  content_type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  size_bytes: 1024,
  revision_id: "private-revision",
  content_hash: "private-hash",
  download_url: "private-download",
}
const target = {
  version: 1,
  entity_kind: "sharepoint_drive_item",
  drive_id: "private-drive",
  item_id: "private-item",
  kind: "file",
  label: "Report.xlsx",
}
const args = {
  name: "Report.xlsx",
  content: null,
  source,
  folder: null,
  _source: details,
  _library: "Operations",
  _target: { drive_id: "private-drive" },
}
const fields: ToolUiField[] = [
  {
    key: "content",
    label: "Content",
    format: "multiline",
    editable: true,
    secondary: true,
    min_rows: 0,
    options: [],
    placeholder: "",
  },
  {
    key: "source",
    label: "Source File",
    format: "entity",
    entity_kind: "file",
    editable: true,
    secondary: true,
    min_rows: 0,
    options: [],
    placeholder: "",
  },
]
const controls = (): ToolApprovalDecisionControls => ({
  decision: { decision: "pending", edits: {}, message: "" },
  error: null,
  onDecisionChange: vi.fn(),
  onRetry: vi.fn(),
  onReview: vi.fn(),
  pendingCount: 1,
  submitting: false,
})
function render(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { enabled: false, retry: false } } })
  return renderToStaticMarkup(
    createElement(
      QueryClientProvider,
      { client },
      createElement(ToolConversationContext, { value: "conversation" }, node)
    )
  )
}
function button(label: string) {
  const match = vi.mocked(Button).mock.calls.find(([props]) => props.children === label)
  if (!match) throw new Error(`Missing button ${label}`)
  return match[0]
}

beforeEach(() => vi.clearAllMocks())

describe("SharePoint source approval", () => {
  it.each([
    [
      "sharepoint_update_file",
      sharePointUpdateFilePresenter,
      { ...args, file: target, expected_version: "private-etag" },
    ],
  ] as const)(
    "shows reviewed metadata and the existing File picker for %s",
    (name, presenter, input) => {
      const html = render(
        presenter.render({
          activity: {
            id: "call",
            kind: "approval",
            name,
            status: "awaiting_approval",
            args: input,
          },
          approvalDecision: controls(),
          compact: false,
          defaultOpen: true,
          live: false,
          providerKey: "sharepoint",
          ui: {
            icon: "sharepoint",
            running_label: "Saving",
            completed_label: "Saved",
            failed_label: "Failed",
            approval_title: "Save",
            approval_prompt: "Review",
            approve_label: "Save",
            arg_fields: [
              ...fields,
              {
                key: "expected_version",
                label: "Version",
                format: "text",
                editable: false,
                secondary: false,
                min_rows: 0,
                options: [],
                placeholder: "",
              },
            ],
            result_fields: [],
          },
        })
      )
      expect(html).toContain("Report.xlsx")
      expect(html).not.toContain("private-etag")
      expect(html).toContain("1.0 KB")
      expect(html).not.toMatch(/private-(revision|hash|download)/)
      const picker = vi
        .mocked(EntityFieldInput)
        .mock.calls.find(([props]) => props.field.key === "source")?.[0]
      expect(picker?.field.entity_kind).toBe("file")
      expect(picker?.value).toEqual(source)
      expect(picker?.field.editable).toBe(true)
    }
  )

  it.each([
    [{ content: "Text" }, "Choose either text content or a workspace File, not both."],
    [
      { source: { ...source, entity_id: "other-file" } },
      "The selected File must be checked before you can approve.",
    ],
    [
      { _source: { ...details, size_bytes: -1 } },
      "The selected File must be checked before you can approve.",
    ],
  ])("blocks invalid content or unreviewed sources %j", (patch, reason) => {
    expect(validateSharePointWriteArgs(sharePointWriteFileArgs({ ...args, ...patch }))).toBe(reason)
    expect(
      validateSharePointWriteArgs(
        sharePointUpdateFileArgs({ ...args, file: target, expected_version: "v1", ...patch })
      )
    ).toBe(reason)
  })

  it("accepts the reviewed File and ignores a changed display label", () => {
    expect(validateSharePointWriteArgs(sharePointWriteFileArgs(args))).toBeNull()
    expect(
      validateSharePointWriteArgs(
        sharePointWriteFileArgs({ ...args, source: { ...source, label: "Updated label" } })
      )
    ).toBeNull()
  })

  it.each([
    { ...source, entity_kind: "sharepoint_drive_item" },
    { ...source, entity_id: "" },
  ])("rejects malformed source references %j", (value) => {
    expect(sharePointWriteFileArgs({ ...args, source: value })).toBeNull()
  })

  it("returns to the proposed text and keeps unrelated edits", () => {
    const parsed = sharePointWriteFileArgs({ ...args, source: null })
    if (!parsed) throw new Error("Expected args")
    const control = controls()
    control.decision.edits = { name: "Renamed.txt", content: null }
    render(
      createElement(SharePointFileSource, { args: parsed, controls: control, disabled: false })
    )
    button("Use the Proposed Text").onClick?.({
      ...({ type: "click" } as MouseEvent<HTMLButtonElement>),
      preventBaseUIHandler: vi.fn(),
    })
    expect(control.onDecisionChange).toHaveBeenCalledWith({
      decision: "pending",
      message: "",
      edits: { name: "Renamed.txt" },
    })
  })

  it("clears text before reviewing a File and builds executable arguments only", () => {
    const textArgs = { ...args, content: "Text", source: null }
    const parsed = sharePointWriteFileArgs(textArgs)
    if (!parsed) throw new Error("Expected args")
    const control = controls()
    render(
      createElement(SharePointFileSource, { args: parsed, controls: control, disabled: false })
    )
    button("Use a File Instead").onClick?.({
      ...({ type: "click" } as MouseEvent<HTMLButtonElement>),
      preventBaseUIHandler: vi.fn(),
    })
    expect(control.onDecisionChange).toHaveBeenCalledWith({
      decision: "pending",
      message: "",
      edits: { content: null },
    })
    const replay = { name: args.name, content: "Text", source: null, folder: null }
    const payload = buildResumeDecisions(
      [
        {
          name: "sharepoint_write_file",
          ...approvalIdentity("call"),
          tool_call_id: "call",
          args: textArgs,
          replay_args: replay,
        },
      ],
      { call: { decision: "approved", message: "", edits: { source, content: null } } },
      () => fields
    )
    expect(payload).toEqual([
      {
        approval_id: "call",
        tool_call_id: "call",
        decision: "approved",
        override_args: { ...replay, source, content: null },
      },
    ])
    expect(JSON.stringify(payload)).not.toMatch(/private-(revision|hash|download)/)
  })

  it("checks a picked File once and leaves the proposed File alone", () => {
    Reflect.set(globalThis, "IS_REACT_ACT_ENVIRONMENT", true)
    const root = createRoot(document.createElement("div"))
    const onReview = vi.fn()
    const show = (input: unknown, patch: Partial<ToolApprovalDecisionControls> = {}) => {
      const parsed = sharePointWriteFileArgs(input)
      if (!parsed) throw new Error("Expected args")
      act(() => {
        root.render(
          createElement(SharePointFileSource, {
            args: parsed,
            controls: { ...controls(), onReview, ...patch },
            disabled: false,
          })
        )
      })
    }
    show(args)
    expect(onReview).not.toHaveBeenCalled()

    const other = { ...source, entity_id: "other-file" }
    const picked = { ...args, source: other }
    const decision = { decision: "pending", edits: { source: other }, message: "" } as const
    show(picked, { decision })
    expect(onReview).toHaveBeenCalledOnce()

    // A failed check, then an edit or Decline that clears its error, doesn't check again by itself.
    show(picked, { decision, error: "Unavailable" })
    show(picked, { decision: { ...decision, edits: { source: other, name: "New.xlsx" } } })
    expect(onReview).toHaveBeenCalledOnce()
    act(() => {
      root.unmount()
    })
  })
})
