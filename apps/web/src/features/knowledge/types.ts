// apps/web/src/features/knowledge/types.ts

import type { UntrustedNode } from "@/components/tool-ui/untrusted-node"

export type KbProcessingStatus = "pending" | "processing" | "ready" | "error"
export type KbSourceSyncStatus = "pending" | "ready" | "error" | "unavailable" | "disconnected"
export type KbSourceType = "upload" | "url" | "manual" | "conversation" | "integration"
export type KbContent = string | UntrustedNode

export type KbDocument = {
  id: string
  scope: "workspace" | "platform"
  workspace_id: string | null
  is_published: boolean
  can_manage_platform: boolean
  title: string
  source_type: KbSourceType
  status: KbProcessingStatus
  source_sync_status: KbSourceSyncStatus | null
  source_synced_at: string | null
  processing_error: string | null
  processing_attempts: number
  is_private: boolean
  chunk_count: number
  created_by_user_id: string | null
  created_at: string
  updated_at: string
}

export type KbDocumentsListResponse = {
  documents: KbDocument[]
  total: number
  limit: number
  offset: number
}

export type KbDocumentDetail = KbDocument & {
  concept_id: string | null
  source_updated_at: string | null
  summary: string | null
  external_url: string | null
  content_md: KbContent | null
  meta: Record<string, unknown>
}

type KbSearchResult = {
  id: string
  document_id: string
  scope: "workspace" | "platform"
  chunk_index: number
  content: KbContent
  context_line: string | null
  char_start: number
  char_end: number
  meta: Record<string, unknown>
  pending_embedding: boolean
  title: string
  source_type: KbSourceType
  external_url: string | null
  is_private: boolean
  score: number
  sources: string[]
}

export type KbSearchResponse = {
  results: KbSearchResult[]
  mode: "hybrid" | "lexical_fallback"
  query: string
}

export type ListKbDocumentsParams = {
  scope?: "workspace" | "platform"
  limit?: number
  offset?: number
  sourceType?: KbSourceType
  status?: KbProcessingStatus
  isPrivate?: boolean
  search?: string
}

export type KbManualDocumentCreateRequest = {
  title: string
  content_md: string
  is_private: boolean
}

export type KbUrlDocumentCreateRequest = {
  url: string
  title: string
  is_private: boolean
}

export type KbFileDocumentCreateRequest = {
  file_id: string
  title?: string
  is_private: boolean
}

export type KbIntegrationSourceReference = Record<string, unknown>

type KbIntegrationSourceSummary = {
  reference: KbIntegrationSourceReference
  title: string
  url: string
  source_updated_at: string | null
}

export type KbIntegrationSourceSearchResult = KbIntegrationSourceSummary & {
  external_id: string
  importable: boolean
  browsable: boolean
  subtitle: string | null
}

export type KbIntegrationSourceSearchPage = {
  items: KbIntegrationSourceSearchResult[]
  next_cursor: string | null
  hidden_count: number
}

export type KbIntegrationSourcePreview = KbIntegrationSourceSummary & {
  external_id: string
  markdown_excerpt: string
}

export type KbIntegrationSourcePreviewRequest = {
  integration_resource_id: string
  source: string | KbIntegrationSourceReference
}

export type KbIntegrationDocumentCreateRequest = KbIntegrationSourcePreviewRequest & {
  title?: string
  is_private: boolean
}

export type KbIntegrationContainerImportRequest = {
  integration_resource_id: string
  container: KbIntegrationSourceReference
  title: string
  recursive: boolean
  is_private: boolean
  keep_in_sync: boolean
}

export type KbIntegrationContainerImportQueued = {
  job_id: string
}

export type KbSyncedContainerStatus =
  "ready" | "access_lost" | "disconnected" | "write_access" | "failed"

// A folder whose new files are imported automatically.
export type KbSyncedContainer = {
  id: string
  integration_resource_id: string
  provider_key: string | null
  resource_name: string | null
  title: string | null
  recursive: boolean
  is_private: boolean
  last_checked_at: string | null
  last_status: KbSyncedContainerStatus
  created_at: string
}

export type KbSyncedContainersResponse = {
  items: KbSyncedContainer[]
}

// A folder import this browser session started and hasn't seen finish.
export type KbRunningContainerImport = {
  jobId: string
  title: string
}

export type KbDocumentUpdateRequest = {
  title?: string
  content_md?: string
  is_private?: boolean
}

export type PlatformKbManualDocumentCreateRequest = {
  title: string
  content_md: string
}

export type PlatformKbFileDocumentCreateRequest = {
  file_id: string
  file_revision_id: string
  title?: string
}

export type PlatformKbDocumentUpdateRequest = {
  title?: string
  content_md?: string
}
