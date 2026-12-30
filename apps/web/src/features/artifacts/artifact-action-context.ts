// apps/web/src/features/artifacts/artifact-action-context.ts

import { createContext } from "react"

import type { ArtifactAction, ArtifactActionStatus, WidgetInputValue } from "@/lib/widgets"

export type ArtifactActionRequest = {
  artifactId: string
  versionId: string
  action: ArtifactAction
  values: Record<string, WidgetInputValue>
  // False once the frame that asked has gone.
  isOpen: () => boolean
}

// How an Artifact frame reaches the one place in the app that shows a change for approval.
export const ArtifactActionContext = createContext<
  ((request: ArtifactActionRequest) => Promise<ArtifactActionStatus>) | null
>(null)
