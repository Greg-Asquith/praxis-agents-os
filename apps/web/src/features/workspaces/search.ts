// apps/web/src/features/workspaces/search.ts

import { isOneOf } from "@/lib/guards"

export type WorkspaceSettingsTab =
  | "details"
  | "members"
  | "invitations"
  | "default-context"
  | "brand-kits"
  | "tools"
  | "classifiers"
  | "do-not-email"
  | "usage"
  | "audit"

const WORKSPACE_SETTINGS_TABS: ReadonlySet<WorkspaceSettingsTab> = new Set([
  "details",
  "members",
  "invitations",
  "default-context",
  "brand-kits",
  "tools",
  "classifiers",
  "do-not-email",
  "usage",
  "audit",
])

export type WorkspaceSettingsSearch = { tab?: WorkspaceSettingsTab }

export function validateWorkspaceSettingsSearch(
  search: Record<string, unknown>
): WorkspaceSettingsSearch {
  return isOneOf(WORKSPACE_SETTINGS_TABS, search["tab"]) ? { tab: search["tab"] } : {}
}
