// apps/web/src/features/artifacts/format.ts

import type { ArtifactSummary, ArtifactType } from "@/features/artifacts/types"
import { ApiError, getErrorMessage } from "@/lib/api/errors"

// Plain words for each kind; the stored type values keep their technical names.
const ARTIFACT_TYPE_LABELS = {
  html: "Page",
  markdown: "Document",
  mermaid: "Diagram",
  csv: "Table",
  "image-ref": "Image",
  widget: "Widget",
} satisfies Record<ArtifactType, string>

export const ARTIFACT_TYPES = new Set(Object.keys(ARTIFACT_TYPE_LABELS) as ArtifactType[])

export function artifactTypeLabel(type: ArtifactType) {
  return ARTIFACT_TYPE_LABELS[type]
}

// A widget has a fixed size, so it has no full-size view.
export function hasFullSizeView(type: ArtifactType) {
  return type !== "widget"
}

// Platform saves carry the reviewed version; the API answers a stale review with a conflict.
export function isStaleArtifactError(error: unknown) {
  return error instanceof ApiError && error.status === 409
}

export function describeArtifactSaveError(error: unknown) {
  return isStaleArtifactError(error)
    ? "This artifact changed since you opened it. Review the latest version, then try again."
    : getErrorMessage(error)
}

export type ArtifactBadgeSource = Pick<ArtifactSummary, "scope" | "is_published"> & {
  is_live?: boolean
  published_version_id?: string | null
}

// Only management reads include unpublished rows; tenant reads never reach the second branch.
export function publicationLabel(artifact: ArtifactBadgeSource) {
  if (artifact.scope !== "platform" || artifact.is_published) return null
  return artifact.published_version_id ? "Withdrawn" : "Unpublished"
}
