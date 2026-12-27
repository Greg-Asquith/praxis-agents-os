// apps/web/src/features/artifacts/search.ts

import { ARTIFACT_TYPES } from "@/features/artifacts/format"
import type { ArtifactSortField, ArtifactType } from "@/features/artifacts/types"
import { isOneOf } from "@/lib/guards"
import { validateListSearch, type ListSearch } from "@/lib/list-search"

const ARTIFACT_SORT_FIELDS = new Set<ArtifactSortField>(["title", "updated_at"])

export type ArtifactsSearch = ListSearch<ArtifactSortField> & { kind?: ArtifactType }

export type ArtifactDetailSearch = {
  edit?: true
  platform?: true
}

export type ArtifactViewSearch = {
  version?: string
}

export function validateArtifactsSearch(search: Record<string, unknown>): ArtifactsSearch {
  const kind = search["kind"]
  return {
    ...validateListSearch(search, ARTIFACT_SORT_FIELDS),
    ...(isOneOf(ARTIFACT_TYPES, kind) ? { kind } : {}),
  }
}

export function validateArtifactDetailSearch(
  search: Record<string, unknown>
): ArtifactDetailSearch {
  return {
    ...(search["edit"] === true ? { edit: true } : {}),
    ...(search["platform"] === true ? { platform: true } : {}),
  }
}

export function validateArtifactViewSearch(search: Record<string, unknown>): ArtifactViewSearch {
  const version = search["version"]
  return typeof version === "string" && version ? { version } : {}
}
