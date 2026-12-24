// apps/web/tests/features/integrations/components/context-select-model.test.ts

import { expect, it } from "vitest"

import {
  buildContextOptionSections,
  filterContextOptionSections,
  pinContextOptions,
} from "@/features/integrations/components/context-select-model"
import type { IntegrationContextGroup, IntegrationResource } from "@/features/integrations/types"

function resource(id: string, providerKey: string, name: string, connection: string) {
  return {
    connection_label: connection,
    connection_owner_scope: "workspace",
    display_name: name,
    id,
    provider_key: providerKey,
  } as IntegrationResource
}

const sections = buildContextOptionSections({
  contextGroups: [
    {
      created_at: "2026-07-21T12:00:00Z",
      created_by_user_id: "user-1",
      id: "g1",
      members: [],
      name: "Acme Retainer",
      updated_at: "2026-07-21T12:00:00Z",
      workspace_id: "workspace-1",
    } satisfies IntegrationContextGroup,
  ],
  personalProviders: [],
  resources: [
    resource("r1", "google_ads", "Zeta Shoes", "Agency Manager"),
    resource("r2", "google_ads", "Acme UK", "Agency Manager"),
    resource("r3", "gmail", "Inbox", "Acme Support"),
  ],
})

function keys(result: typeof sections) {
  return result.map((section) => [section.id, ...section.items.map((item) => item.key)])
}

it("groups resources by provider under the context groups, in name order", () => {
  expect(keys(sections)).toEqual([
    ["groups", "group:g1"],
    ["provider:gmail", "resource:r3"],
    ["provider:google_ads", "resource:r2", "resource:r1"],
  ])
})

it("matches every search word against the name, provider, and connection", () => {
  expect(keys(filterContextOptionSections(sections, "  ACME google "))).toEqual([
    ["provider:google_ads", "resource:r2"],
  ])
  expect(keys(filterContextOptionSections(sections, "acme"))).toEqual([
    ["groups", "group:g1"],
    ["provider:gmail", "resource:r3"],
    ["provider:google_ads", "resource:r2"],
  ])
})

it("moves the options chosen at open into a first section without repeating them", () => {
  expect(keys(pinContextOptions(sections, new Set(["resource:r3", "resource:r1"])))).toEqual([
    ["selected", "resource:r3", "resource:r1"],
    ["groups", "group:g1"],
    ["provider:google_ads", "resource:r2"],
  ])
})
