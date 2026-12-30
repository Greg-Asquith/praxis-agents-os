// apps/web/src/features/artifacts/components/artifact-frame.tsx

import { use } from "react"

import { WidgetFrame } from "@/components/html/widget-frame"
import { ArtifactActionContext } from "@/features/artifacts/artifact-action-context"
import { artifactViewUrlQueryOptions } from "@/features/artifacts/api/create-view-url"
import { readArtifactData } from "@/features/artifacts/api/read-artifact-data"
import { runArtifactModelCall } from "@/features/artifacts/api/run-artifact-model-call"
import { ApiError } from "@/lib/api/errors"
import type { ArtifactModelAnswer, LiveSettings } from "@/lib/widgets"

// Shows one version of an HTML Artifact that reads data, and answers its reads for the person
// looking at it.
export function ArtifactFrame({
  artifactId,
  className,
  settings,
  title,
  versionId,
}: {
  artifactId: string
  className?: string
  settings: LiveSettings
  title: string
  versionId: string
}) {
  const runAction = use(ArtifactActionContext)
  return (
    <WidgetFrame
      className={className}
      fill
      key={versionId}
      kind="artifact"
      onAction={
        runAction
          ? async ({ key, ...request }) => {
              const action = settings.actions?.find((item) => item.key === key)
              return action
                ? runAction({ ...request, action, artifactId, versionId })
                : "unavailable"
            }
          : undefined
      }
      onModelCall={(request) => askModel({ ...request, artifactId, versionId })}
      readData={(request) => readArtifactData({ ...request, artifactId, versionId })}
      settings={settings}
      title={title}
      viewUrlQuery={artifactViewUrlQueryOptions(artifactId, versionId)}
    />
  )
}

// The script learns the answer, or one word for why there is none.
async function askModel(
  request: Parameters<typeof runArtifactModelCall>[0]
): Promise<ArtifactModelAnswer> {
  try {
    const result = await runArtifactModelCall(request)
    if (result.status === "done") {
      return result.text === null ? { status: "failed" } : { status: "done", text: result.text }
    }
    return { status: result.status }
  } catch (error) {
    // A member who can only read the workspace can't ask a model.
    return { status: error instanceof ApiError && error.status === 403 ? "unavailable" : "failed" }
  }
}
