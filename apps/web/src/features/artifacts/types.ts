// apps/web/src/features/artifacts/types.ts

import type { LiveSettings } from "@/lib/widgets"

export type ArtifactType = "html" | "markdown" | "mermaid" | "csv" | "image-ref" | "widget"
export type ArtifactScope = "workspace" | "platform"
export type ArtifactScopeFilter = "all" | ArtifactScope
export type ArtifactSortDirection = "asc" | "desc"
export type ArtifactSortField = "title" | "updated_at"

export type ArtifactViewGrant = {
  url: string
  expires_at: string
}

export type ArtifactVersion = {
  id: string
  created_at: string
  created_by_user_id: string | null
  created_by_agent_id: string | null
  created_by_system: boolean
  size_bytes: number
  revision_number: number
  revision_kind: "create" | "edit" | "restore"
  restored_from_revision_id: string | null
  // What a widget, or an HTML Artifact that shows live data, declares. Null for everything else.
  live_settings: LiveSettings | null
}

export type ArtifactSummary = {
  id: string
  scope: ArtifactScope
  workspace_id: string | null
  is_published: boolean
  can_manage_platform: boolean
  can_edit: boolean
  agent_id: string | null
  conversation_id: string | null
  run_id: string | null
  current_version_id: string
  artifact_type: ArtifactType
  title: string
  created_at: string
  updated_at: string
  version_count: number
  // True for an HTML Artifact whose current version shows live data.
  is_live: boolean
}

export type Artifact = Omit<ArtifactSummary, "version_count"> & {
  versions: ArtifactVersion[]
}

// Management reads carry the published pointer; null means never published.
export type PlatformArtifactSummary = ArtifactSummary & { published_version_id: string | null }
export type PlatformArtifact = Artifact & { published_version_id: string | null }

export type ArtifactListResponse = {
  items: ArtifactSummary[]
  total: number
  limit: number
  offset: number
}

export type PlatformArtifactListResponse = Omit<ArtifactListResponse, "items"> & {
  items: PlatformArtifactSummary[]
}

// The model's answer to one request from an Artifact, or why there is none.
export type ArtifactModelResult = {
  status: "done" | "failed" | "unavailable" | "limited"
  text: string | null
  reason: string | null
}

// How one change an Artifact asked for stands. It carries nothing the tool returned.
export type ArtifactActionResult = {
  status:
    | "awaiting_approval"
    | "running"
    | "done"
    | "declined"
    | "failed"
    | "no_result"
    | "unavailable"
    | "limited"
  run_id: string | null
  reason: "old_version" | "daily_limit" | "tool_off" | "no_access" | "not_connected" | null
}

export type ArtifactContent = {
  content: string | null
  content_type: string
  size_bytes: number
  download_url: string | null
}

type ArtifactShare = {
  id: string
  token_prefix: string
  expires_at: string
  version_id: string
  created_at: string
  created_by_user_id: string | null
  creator_display: string | null
  revoked_at: string | null
  revoked_by_user_id: string | null
  last_accessed_at: string | null
  access_count: number
}

export type ArtifactShareListResponse = {
  items: ArtifactShare[]
}

export type ArtifactShareCreated = {
  id: string
  share_url: string
  token_prefix: string
  expires_at: string
  version_id: string
}
