// apps/web/tests/features/conversations/approval-decisions.test.ts

import { describe, expect, it } from "vitest"

import type { ApprovalField } from "@/components/tool-ui/approval-card"
import {
  approvalRevisionIsReady,
  DEFAULT_APPROVAL_DECISION,
  buildResumeDecisions,
  shouldSubmitDecisions,
  summarizeApprovalDecisions,
  type ApprovalDecisionMap,
} from "@/features/conversations/approval-decisions"
import type { PendingToolApproval } from "@/features/conversations/types"
import { approvalIdentity } from "../../support/approvals"

const approvals: PendingToolApproval[] = [
  {
    ...approvalIdentity("tool-1"),
    tool_call_id: "tool-1",
    name: "read_file",
    args: { file_id: "file-1" },
  },
  {
    ...approvalIdentity("tool-2"),
    tool_call_id: "tool-2",
    name: "send_email",
    args: { to: "user@example.com" },
  },
  {
    ...approvalIdentity("tool-3"),
    tool_call_id: "tool-3",
    name: "write_file",
    args: { name: "draft.md" },
  },
]

describe("approval decision helpers", () => {
  it("sends a provider confirmation choice without editing its arguments", () => {
    const approval: PendingToolApproval = {
      ...approvalIdentity("vendor"),
      tool_call_id: "vendor",
      name: "google_drive_trash_file",
      args: { file_id: "file-1" },
    }
    const decisions: ApprovalDecisionMap = {
      vendor: {
        decision: "approved",
        edits: { file_id: "file-2" },
        message: "",
        vendorChoice: "ALLOW_ONCE",
      },
    }
    expect(buildResumeDecisions([approval], decisions)).toEqual([
      {
        approval_id: "vendor",
        tool_call_id: "vendor",
        decision: "approved",
        vendor_choice: "ALLOW_ONCE",
      },
    ])
  })

  it.each([true])("serialises boolean edits from %s with replay arguments", (original) => {
    const approval: PendingToolApproval = {
      ...approvalIdentity("scalar"),
      tool_call_id: "scalar",
      name: "update_settings",
      args: { enabled: original, _label: "Display only" },
      replay_args: { enabled: original, target: "retained", metadata: { version: 1 } },
    }
    const decisions: ApprovalDecisionMap = {
      scalar: { decision: "approved", edits: { enabled: !original }, message: "" },
    }
    expect(buildResumeDecisions([approval], decisions)).toEqual([
      {
        approval_id: "scalar",
        tool_call_id: "scalar",
        decision: "approved",
        override_args: { enabled: !original, target: "retained", metadata: { version: 1 } },
      },
    ])
    decisions["scalar"] = { decision: "approved", edits: { enabled: original }, message: "" }
    expect(buildResumeDecisions([approval], decisions)).toEqual([
      {
        approval_id: "scalar",
        tool_call_id: "scalar",
        decision: "approved",
        override_args: null,
      },
    ])
  })

  it.each(["true", null])("rejects a boolean edit over original %j", (enabled) => {
    expect(
      buildResumeDecisions(
        [
          {
            ...approvalIdentity("scalar"),
            tool_call_id: "scalar",
            name: "update_settings",
            args: { enabled },
          },
        ],
        { scalar: { decision: "approved", edits: { enabled: true }, message: "" } }
      )
    ).toBe("This request can no longer be edited. Refresh and try again.")
  })

  it("summarizes pending, approved, and denied decisions", () => {
    const decisions: ApprovalDecisionMap = {
      "tool-1": { decision: "approved", message: "", edits: {} },
      "tool-2": { decision: "denied", message: "No", edits: {} },
    }

    expect(summarizeApprovalDecisions(approvals, decisions)).toEqual({
      allDecided: false,
      approved: 1,
      denied: 1,
      pending: 1,
    })
    expect(summarizeApprovalDecisions(approvals.slice(0, 2), decisions)).toEqual({
      allDecided: true,
      approved: 1,
      denied: 1,
      pending: 0,
    })
  })

  it("submits when a new decision completes the set", () => {
    const pending = DEFAULT_APPROVAL_DECISION
    const approved = { decision: "approved", message: "", edits: {} } as const
    const allApproved = { allDecided: true, approved: 2, denied: 0, pending: 0 }

    expect(shouldSubmitDecisions(pending, approved, allApproved)).toBe(true)
    expect(shouldSubmitDecisions(approved, approved, allApproved)).toBe(false)
    expect(
      shouldSubmitDecisions(pending, approved, {
        allDecided: true,
        approved: 1,
        denied: 1,
        pending: 0,
      })
    ).toBe(true)
    expect(
      shouldSubmitDecisions(pending, approved, {
        allDecided: false,
        approved: 1,
        denied: 0,
        pending: 1,
      })
    ).toBe(false)
    expect(
      shouldSubmitDecisions(
        pending,
        { decision: "denied", message: "", edits: {} },
        {
          allDecided: true,
          approved: 0,
          denied: 1,
          pending: 0,
        }
      )
    ).toBe(true)
  })

  it("requires a decision for every request", () => {
    expect(buildResumeDecisions(approvals, {})).toBe(
      "Choose approve or decline for every tool request."
    )
  })

  it("merges trimmed edits into the full original argument object", () => {
    const searchApproval: PendingToolApproval = {
      ...approvalIdentity("search-1"),
      tool_call_id: "search-1",
      name: "web_search",
      args: { query: "Praxis Agents", model_provider: "openai", metadata: { source: "agent" } },
    }

    expect(
      buildResumeDecisions([searchApproval], {
        "search-1": { decision: "approved", message: "", edits: { query: "  UK pricing  " } },
      })
    ).toEqual([
      {
        decision: "approved",
        override_args: {
          query: "UK pricing",
          model_provider: "openai",
          metadata: { source: "agent" },
        },
        approval_id: "search-1",
        tool_call_id: "search-1",
      },
    ])
  })

  it("sends no override when edits are unchanged or only whitespace", () => {
    const searchApproval: PendingToolApproval = {
      ...approvalIdentity("search-1"),
      tool_call_id: "search-1",
      name: "web_search",
      args: { query: "Praxis Agents", model_provider: "openai" },
    }

    expect(
      buildResumeDecisions([searchApproval], {
        "search-1": { decision: "approved", message: "", edits: { query: " Praxis Agents " } },
      })
    ).toEqual([
      {
        decision: "approved",
        override_args: null,
        approval_id: "search-1",
        tool_call_id: "search-1",
      },
    ])
    expect(
      buildResumeDecisions([searchApproval], {
        "search-1": { decision: "approved", message: "", edits: { query: "   " } },
      })
    ).toEqual([
      {
        decision: "approved",
        override_args: null,
        approval_id: "search-1",
        tool_call_id: "search-1",
      },
    ])
  })

  it("merges edited staged writes over replay args instead of the display projection", () => {
    const writeApproval: PendingToolApproval = {
      ...approvalIdentity("write-1"),
      tool_call_id: "write-1",
      name: "write_file",
      args: {
        name: "draft.md",
        content: "[staged for approval; content omitted]",
        content_bytes: 21,
        content_sha256: "display-hash",
      },
      replay_args: {
        name: "draft.md",
        content_ref: "workspaces/ws/agent-runs/run/staged-tool-inputs/content.txt",
      },
    }

    expect(
      buildResumeDecisions([writeApproval], {
        "write-1": { decision: "approved", message: "", edits: { name: "final.md" } },
      })
    ).toEqual([
      {
        decision: "approved",
        override_args: {
          name: "final.md",
          content_ref: "workspaces/ws/agent-runs/run/staged-tool-inputs/content.txt",
        },
        approval_id: "write-1",
        tool_call_id: "write-1",
      },
    ])
  })

  it("merges typed number, list, and key/value edits structurally", () => {
    const approval: PendingToolApproval = {
      ...approvalIdentity("typed-1"),
      tool_call_id: "typed-1",
      name: "typed_write",
      args: {
        importance: 3,
        recipients: ["one@example.com"],
        fields: {
          Name: "Praxis",
          Score: 3,
          Active: true,
          Linked: [{ id: "record-1" }],
        },
      },
    }

    expect(
      buildResumeDecisions([approval], {
        "typed-1": {
          decision: "approved",
          message: "",
          edits: {
            importance: 5,
            recipients: ["two@example.com", "three@example.com"],
            fields: { Name: "Praxis Agents", Score: 4, Active: false },
          },
        },
      })
    ).toEqual([
      {
        decision: "approved",
        override_args: {
          importance: 5,
          recipients: ["two@example.com", "three@example.com"],
          fields: {
            Name: "Praxis Agents",
            Score: 4,
            Active: false,
            Linked: [{ id: "record-1" }],
          },
        },
        approval_id: "typed-1",
        tool_call_id: "typed-1",
      },
    ])
  })

  it("replaces record rows exactly while preserving typed cell values", () => {
    const approval: PendingToolApproval = {
      ...approvalIdentity("records-1"),
      tool_call_id: "records-1",
      name: "records_write",
      args: {
        rows: [
          { text: "old", match_type: "EXACT", score: 1 },
          { text: "remove me", match_type: "PHRASE", score: 2 },
        ],
        mode: "apply",
      },
    }
    const editedRows = [
      { text: "new", match_type: "PHRASE", score: 1.5 },
      { text: "added", match_type: "EXACT", score: 3 },
    ]

    expect(
      buildResumeDecisions([approval], {
        "records-1": {
          decision: "approved",
          message: "",
          edits: { rows: editedRows },
        },
      })
    ).toEqual([
      {
        decision: "approved",
        override_args: { rows: editedRows, mode: "apply" },
        approval_id: "records-1",
        tool_call_id: "records-1",
      },
    ])
  })

  it("sends no override for untouched record rows", () => {
    const rows = [{ text: "jobs", match_type: "EXACT" }]
    const approval: PendingToolApproval = {
      ...approvalIdentity("records-1"),
      tool_call_id: "records-1",
      name: "records_write",
      args: { rows },
    }

    expect(
      buildResumeDecisions([approval], {
        "records-1": {
          decision: "approved",
          message: "",
          edits: { rows: rows.map((row) => ({ ...row })) },
        },
      })
    ).toEqual([
      {
        decision: "approved",
        override_args: null,
        approval_id: "records-1",
        tool_call_id: "records-1",
      },
    ])
  })

  it("rejects incomplete record edits using the declared presentation", () => {
    const approval: PendingToolApproval = {
      ...approvalIdentity("records-1"),
      tool_call_id: "records-1",
      name: "records_write",
      args: { rows: [{ text: "jobs", match_type: "EXACT" }] },
    }
    const fields: ApprovalField[] = [
      {
        key: "rows",
        label: "Negative Keywords",
        format: "records",
        editable: true,
        min_rows: 1,
        options: [],
        placeholder: "",
        secondary: false,
        columns: [
          { key: "text", label: "Keyword", options: [], placeholder: "", required: true },
          {
            key: "match_type",
            label: "Match Type",
            options: ["EXACT", "PHRASE"],
            placeholder: "",
            required: true,
          },
        ],
      },
    ]
    const fieldsForTool = () => fields

    for (const rows of [[], [{ text: "  ", match_type: "EXACT" }]]) {
      expect(
        buildResumeDecisions(
          [approval],
          {
            "records-1": {
              decision: "approved",
              message: "",
              edits: { rows },
            },
          },
          fieldsForTool
        )
      ).toBe("This request can no longer be edited. Refresh and try again.")
    }
  })

  it("sends a nested structured edit whole, and only when its field is declared", () => {
    const ads = [{ name: "Spring", ad_sets: [{ adset_id: "8" }], cards: [{ headline: "A" }] }]
    const approval: PendingToolApproval = {
      ...approvalIdentity("ads-1"),
      tool_call_id: "ads-1",
      name: "create_ads",
      args: { ads, _ad_sets: { "8": { label: "Display only" } } },
      replay_args: { ads, page: { label: "Acme" } },
    }
    const fields: ApprovalField[] = [
      {
        key: "ads",
        label: "Ads",
        format: "structured",
        editable: true,
        min_rows: 0,
        options: [],
        placeholder: "",
        secondary: false,
      },
    ]
    const edited = [{ ...ads[0], cards: [{ headline: "B" }] }]
    const decide = (edit: Record<string, unknown>[], fieldsForTool?: () => ApprovalField[]) =>
      buildResumeDecisions(
        [approval],
        { "ads-1": { decision: "approved", message: "", edits: { ads: edit } } },
        fieldsForTool
      )

    expect(decide(edited, () => fields)).toEqual([
      {
        approval_id: "ads-1",
        tool_call_id: "ads-1",
        decision: "approved",
        override_args: { ads: edited, page: { label: "Acme" } },
      },
    ])
    expect(decide(ads, () => fields)).toEqual([expect.objectContaining({ override_args: null })])
    expect(decide(edited)).toBe("This request can no longer be edited. Refresh and try again.")
  })

  it("does not classify an empty array as records or entity references without metadata", () => {
    const approval: PendingToolApproval = {
      ...approvalIdentity("records-1"),
      tool_call_id: "records-1",
      name: "records_write",
      args: { rows: [{ text: "jobs", match_type: "EXACT" }] },
    }

    expect(
      buildResumeDecisions([approval], {
        "records-1": { decision: "approved", message: "", edits: { rows: [] } },
      })
    ).toBe("This request can no longer be edited. Refresh and try again.")
  })

  it("submits exact structured entity references selected by the operator", () => {
    const original = {
      version: 1 as const,
      entity_kind: "file",
      entity_id: "file-1",
      label: "Draft plan.md",
    }
    const selected = { ...original, entity_id: "file-2", label: "Final plan.md" }
    const approval: PendingToolApproval = {
      ...approvalIdentity("file-1"),
      tool_call_id: "file-1",
      name: "read_file",
      args: { file_id: original, mode: "content" },
    }

    expect(
      buildResumeDecisions([approval], {
        "file-1": {
          decision: "approved",
          message: "",
          edits: { file_id: selected },
        },
      })
    ).toEqual([
      {
        decision: "approved",
        override_args: { file_id: selected, mode: "content" },
        approval_id: "file-1",
        tool_call_id: "file-1",
      },
    ])
  })

  it("submits scoped multi-entity references without flattening their account scope", () => {
    const first = {
      version: 1 as const,
      entity_kind: "google_ads_campaign",
      customer_id: "1234567890",
      campaign_id: "111",
      label: "Spring campaign",
    }
    const second = {
      ...first,
      customer_id: "2222222222",
      campaign_id: "222",
      label: "Summer campaign",
    }
    const approval: PendingToolApproval = {
      ...approvalIdentity("campaigns-1"),
      tool_call_id: "campaigns-1",
      name: "google_ads_link_negative_keyword_list",
      args: { campaign_ids: [first], status: "PAUSED" },
    }

    expect(
      buildResumeDecisions([approval], {
        "campaigns-1": {
          decision: "approved",
          message: "",
          edits: { campaign_ids: [first, second] },
        },
      })
    ).toEqual([
      {
        decision: "approved",
        override_args: { campaign_ids: [first, second], status: "PAUSED" },
        approval_id: "campaigns-1",
        tool_call_id: "campaigns-1",
      },
    ])
  })

  it("preserves integer shape and rejects unsupported edited value shapes", () => {
    const integerApproval: PendingToolApproval = {
      ...approvalIdentity("integer-1"),
      tool_call_id: "integer-1",
      name: "save_memory",
      args: { importance: 3 },
    }

    expect(
      buildResumeDecisions([integerApproval], {
        "integer-1": {
          decision: "approved",
          message: "",
          edits: { importance: 4.5 },
        },
      })
    ).toBe("This request can no longer be edited. Refresh and try again.")

    const unsupportedApproval: PendingToolApproval = {
      ...approvalIdentity("unsupported-1"),
      tool_call_id: "unsupported-1",
      name: "typed_write",
      args: { recipients: [{ address: "one@example.com" }] },
    }
    expect(
      buildResumeDecisions([unsupportedApproval], {
        "unsupported-1": {
          decision: "approved",
          message: "",
          edits: { recipients: ["two@example.com"] },
        },
      })
    ).toBe("This request can no longer be edited. Refresh and try again.")
  })

  it("allows removing scalar rows and cannot overwrite complex read-only rows", () => {
    const approval: PendingToolApproval = {
      ...approvalIdentity("fields-1"),
      tool_call_id: "fields-1",
      name: "airtable_update_record",
      args: {
        fields: {
          Name: "Praxis",
          RemoveMe: "old",
          Linked: [{ id: "record-1" }],
        },
      },
    }

    expect(
      buildResumeDecisions([approval], {
        "fields-1": {
          decision: "approved",
          message: "",
          edits: { fields: { Name: "Praxis", Linked: "clobbered" } },
        },
      })
    ).toEqual([
      {
        decision: "approved",
        override_args: {
          fields: { Name: "Praxis", Linked: [{ id: "record-1" }] },
        },
        approval_id: "fields-1",
        tool_call_id: "fields-1",
      },
    ])
  })

  it("builds approved and denied decisions together", () => {
    expect(
      buildResumeDecisions(approvals.slice(0, 2), {
        "tool-1": { decision: "approved", message: "", edits: {} },
        "tool-2": { decision: "denied", message: "  Too risky.  ", edits: {} },
      })
    ).toEqual([
      {
        decision: "approved",
        override_args: null,
        approval_id: "tool-1",
        tool_call_id: "tool-1",
      },
      {
        decision: "denied",
        message: "Too risky.",
        approval_id: "tool-2",
        tool_call_id: "tool-2",
      },
    ])
  })
})

describe("approval leaf identity", () => {
  const siblings: PendingToolApproval[] = ["child-a", "child-b"].map((owner) => ({
    ...approvalIdentity(`approval-${owner}`, owner),
    tool_call_id: "same-native-id",
    name: "write_file",
    args: { name: `${owner}.txt` },
  }))

  it("keeps sibling decisions and edited arguments independent without rewriting native IDs", () => {
    expect(
      buildResumeDecisions(siblings, {
        "approval-child-a": { decision: "approved", message: "", edits: { name: "edited.txt" } },
        "approval-child-b": { decision: "denied", message: "Do not write", edits: {} },
      })
    ).toEqual([
      {
        approval_id: "approval-child-a",
        tool_call_id: "same-native-id",
        decision: "approved",
        override_args: { name: "edited.txt" },
      },
      {
        approval_id: "approval-child-b",
        tool_call_id: "same-native-id",
        decision: "denied",
        message: "Do not write",
      },
    ])
  })

  it("cannot reuse decisions from a previous suspension", () => {
    expect(
      buildResumeDecisions(siblings, {
        "previous-approval-child-a": { decision: "approved", message: "", edits: {} },
        "previous-approval-child-b": { decision: "approved", message: "", edits: {} },
      })
    ).toContain("every tool request")
  })

  it("rejects duplicated approval identities", () => {
    const duplicated = siblings.map((sibling) => ({ ...sibling, approval_id: "same-approval" }))
    expect(
      buildResumeDecisions(duplicated, {
        "same-approval": { decision: "approved", message: "", edits: {} },
      })
    ).toContain("cannot be reviewed separately")
  })
})

it("keeps stale recovered or streamed proposals unavailable until their revision matches", () => {
  expect(approvalRevisionIsReady("new-round", "old-round")).toBe(false)
  expect(approvalRevisionIsReady("new-round", undefined)).toBe(false)
  expect(approvalRevisionIsReady("new-round", "new-round")).toBe(true)
  expect(approvalRevisionIsReady(null, undefined)).toBe(true)
})

describe("optional entity approval edits", () => {
  const reference = {
    version: 1 as const,
    entity_kind: "file",
    entity_id: "folder-1",
    label: "Reports",
  }
  const field: ApprovalField = {
    key: "folder",
    label: "Folder",
    format: "entity",
    editable: true,
    secondary: true,
    min_rows: 1,
    options: [],
    placeholder: "",
    entity_kind: "file",
  }

  it.each([undefined, reference])("clears an optional entity from %j", (folder) => {
    const args = folder === undefined ? { name: "notes.txt" } : { name: "notes.txt", folder }
    expect(
      buildResumeDecisions(
        [{ ...approvalIdentity("write"), tool_call_id: "write", name: "write_file", args }],
        { write: { decision: "approved", message: "", edits: { folder: null } } },
        () => [field]
      )
    ).toEqual([
      {
        approval_id: "write",
        tool_call_id: "write",
        decision: "approved",
        override_args: folder == null ? null : { name: "notes.txt", folder: null },
      },
    ])
  })

  it("sets an optional date the agent left out and clears one it proposed", () => {
    const date = (key: string): ApprovalField => ({
      ...field,
      key,
      label: key,
      format: "text",
      entity_kind: null,
    })
    expect(
      buildResumeDecisions(
        [
          {
            ...approvalIdentity("create"),
            tool_call_id: "create",
            name: "meta_ads_create_campaign",
            args: { name: "Launch", start_date: "2026-12-11" },
          },
        ],
        {
          create: {
            decision: "approved",
            message: "",
            edits: { start_date: null, end_date: "2026-12-31" },
          },
        },
        () => [date("start_date"), date("end_date")]
      )
    ).toEqual([
      expect.objectContaining({
        override_args: { name: "Launch", start_date: null, end_date: "2026-12-31" },
      }),
    ])
  })

  it.each([undefined, { ...field, secondary: false }, { ...field, editable: false }])(
    "rejects clearing without an editable optional entity declaration: %j",
    (declaration) => {
      expect(
        buildResumeDecisions(
          [
            {
              ...approvalIdentity("write"),
              tool_call_id: "write",
              name: "write_file",
              args: { folder: reference },
            },
          ],
          { write: { decision: "approved", message: "", edits: { folder: null } } },
          () => (declaration ? [declaration] : undefined)
        )
      ).toBe("This request can no longer be edited. Refresh and try again.")
    }
  )

  it.each([null, { ...reference, entity_id: "other-folder" }])(
    "rejects a stale or injected locked entity edit %j",
    (folder) => {
      expect(
        buildResumeDecisions(
          [
            {
              ...approvalIdentity("write"),
              tool_call_id: "write",
              name: "write_file",
              args: { folder: reference },
            },
          ],
          { write: { decision: "approved", message: "", edits: { folder } } },
          () => [{ ...field, editable: false }]
        )
      ).toBe("This request can no longer be edited. Refresh and try again.")
    }
  )

  it.each(["folder-id", {}])("rejects clearing a malformed entity value %j", (folder) => {
    expect(
      buildResumeDecisions(
        [
          {
            ...approvalIdentity("write"),
            tool_call_id: "write",
            name: "write_file",
            args: { folder },
          },
        ],
        { write: { decision: "approved", message: "", edits: { folder: null } } },
        () => [field]
      )
    ).toBe("This request can no longer be edited. Refresh and try again.")
  })
})

describe("optional entity list approval edits", () => {
  const listField = (key: string, entityKind: string): ApprovalField => ({
    key,
    label: key,
    format: "entity_list",
    editable: true,
    secondary: true,
    min_rows: 0,
    options: [],
    placeholder: "",
    entity_kind: entityKind,
  })
  // The Meta status tool's three optional target lists.
  const fields = [
    listField("campaigns", "meta_ads_campaign"),
    listField("ad_sets", "meta_ads_ad_set"),
    listField("ads", "meta_ads_ad"),
  ]
  const ref = (entityKind: string, id: string) => ({
    version: 1 as const,
    entity_kind: entityKind,
    account_id: "111",
    id,
    label: id,
  })
  const campaign = ref("meta_ads_campaign", "1")
  const ad = ref("meta_ads_ad", "3")
  const adSet = ref("meta_ads_ad_set", "2")
  const approval: PendingToolApproval = {
    ...approvalIdentity("status"),
    tool_call_id: "status",
    name: "meta_ads_update_status",
    args: { status: "ACTIVE", campaigns: [campaign], ads: [ad] },
  }

  it("adds an absent family and clears a supplied one while another remains", () => {
    expect(
      buildResumeDecisions(
        [approval],
        {
          status: {
            decision: "approved",
            message: "",
            edits: { ad_sets: [adSet], campaigns: null, ads: null },
          },
        },
        () => fields
      )
    ).toEqual([
      {
        approval_id: "status",
        tool_call_id: "status",
        decision: "approved",
        override_args: { status: "ACTIVE", campaigns: null, ads: null, ad_sets: [adSet] },
      },
    ])
  })

  it("rejects adding a list family the presentation doesn't declare optional", () => {
    expect(
      buildResumeDecisions(
        [approval],
        { status: { decision: "approved", message: "", edits: { ad_sets: [adSet] } } },
        () => fields.map((field) => ({ ...field, secondary: false }))
      )
    ).toBe("This request can no longer be edited. Refresh and try again.")
  })
})

describe("optional key-value approval edits", () => {
  const fallbacks: ApprovalField = {
    key: "fallbacks",
    label: "Fallbacks",
    format: "keyvalue",
    editable: true,
    secondary: true,
    min_rows: 0,
    options: [],
    placeholder: "",
  }
  const approval: PendingToolApproval = {
    ...approvalIdentity("merge"),
    tool_call_id: "merge",
    name: "gmail_send_mail_merge",
    args: { subject: "Hi {{first_name}}" },
  }
  const decisions: ApprovalDecisionMap = {
    merge: { decision: "approved", message: "", edits: { fallbacks: { first_name: "there" } } },
  }

  it("fills in an optional key-value field the agent left out", () => {
    expect(buildResumeDecisions([approval], decisions, () => [fallbacks])).toEqual([
      {
        approval_id: "merge",
        tool_call_id: "merge",
        decision: "approved",
        override_args: { subject: "Hi {{first_name}}", fallbacks: { first_name: "there" } },
      },
    ])
  })

  it("still refuses to add a key-value field that isn't optional", () => {
    expect(
      buildResumeDecisions([approval], decisions, () => [{ ...fallbacks, secondary: false }])
    ).toBe("This request can no longer be edited. Refresh and try again.")
  })
})
