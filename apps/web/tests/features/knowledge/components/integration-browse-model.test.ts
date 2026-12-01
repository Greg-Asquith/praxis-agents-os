// apps/web/tests/features/knowledge/components/integration-browse-model.test.ts

import { describe, expect, it } from "vitest"

import {
  integrationBrowseListing,
  integrationBrowsePathReducer,
} from "@/features/knowledge/components/integration-browse-model"
import type { KbIntegrationSourceSearchResult } from "@/features/knowledge/types"

function item(
  overrides: Partial<KbIntegrationSourceSearchResult>
): KbIntegrationSourceSearchResult {
  return {
    browsable: false,
    external_id: "item-1",
    importable: true,
    reference: { drive_id: "drive-1", item_id: "item-1" },
    source_updated_at: null,
    subtitle: null,
    title: "Handbook.docx",
    url: "https://example.sharepoint.com/handbook.docx",
    ...overrides,
  }
}

const policies = item({
  browsable: true,
  external_id: "folder-1",
  importable: false,
  reference: { drive_id: "drive-1", item_id: "folder-1" },
  title: "Policies",
})
const archive = item({
  browsable: true,
  external_id: "folder-2",
  importable: false,
  reference: { drive_id: "drive-1", item_id: "folder-2" },
  title: "Archive",
})

describe("integration browse model", () => {
  it("descends into containers and returns to an earlier level", () => {
    const nested = [policies, archive].reduce(
      (path, opened) => integrationBrowsePathReducer(path, { item: opened, type: "open" }),
      integrationBrowsePathReducer([], { type: "reset" })
    )
    expect(nested).toEqual([
      { reference: { drive_id: "drive-1", item_id: "folder-1" }, title: "Policies" },
      { reference: { drive_id: "drive-1", item_id: "folder-2" }, title: "Archive" },
    ])
    expect(
      integrationBrowsePathReducer(nested, { depth: 1, type: "go-to" }).map((crumb) => crumb.title)
    ).toEqual(["Policies"])
    expect(integrationBrowsePathReducer(nested, { depth: 0, type: "go-to" })).toEqual([])
  })

  it("doesn't descend into an item that can't be browsed", () => {
    expect(integrationBrowsePathReducer([], { item: item({}), type: "open" })).toEqual([])
  })

  it("joins loaded pages and adds up their hidden items", () => {
    expect(
      integrationBrowseListing([
        { hidden_count: 2, items: [policies], next_cursor: "token-1" },
        { hidden_count: 1, items: [item({})], next_cursor: null },
      ])
    ).toEqual({ hiddenCount: 3, items: [policies, item({})] })
  })
})
