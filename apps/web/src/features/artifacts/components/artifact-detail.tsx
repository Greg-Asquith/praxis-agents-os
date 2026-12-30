// apps/web/src/features/artifacts/components/artifact-detail.tsx

import { useId, useState } from "react"
import { useQuery, useSuspenseQueries } from "@tanstack/react-query"
import { ArrowLeftIcon, EllipsisIcon, ExternalLinkIcon, Maximize2Icon } from "lucide-react"
import { Link } from "@tanstack/react-router"

import { Button, buttonVariants } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { WidgetSourceList } from "@/components/html/widget-source-list"
import { RevisionDiff } from "@/components/ui/revision-diff"
import { agentsQueryOptions } from "@/features/agents/api/list-agents"
import { createArtifactViewUrl } from "@/features/artifacts/api/create-view-url"
import { artifactQueryOptions } from "@/features/artifacts/api/get-artifact"
import { artifactVersionContentQueryOptions } from "@/features/artifacts/api/get-artifact-version-content"
import { platformArtifactQueryOptions } from "@/features/artifacts/api/platform-get-artifact"
import { platformArtifactVersionContentQueryOptions } from "@/features/artifacts/api/platform-get-artifact-version-content"
import { ArtifactBadges } from "@/features/artifacts/components/artifact-badges"
import { ArtifactEditDialog } from "@/features/artifacts/components/artifact-edit-dialog"
import { ArtifactPreviewFrame } from "@/features/artifacts/components/artifact-preview-frame"
import { ArtifactRestoreButton } from "@/features/artifacts/components/artifact-restore-button"
import { ArtifactShareDialog } from "@/features/artifacts/components/artifact-share-dialog"
import { ArtifactVersionSelector } from "@/features/artifacts/components/artifact-version-selector"
import { CopyArtifactButton } from "@/features/artifacts/components/copy-artifact-button"
import { PlatformArtifactActions } from "@/features/artifacts/components/platform-artifact-actions"
import { PublishArtifactDialog } from "@/features/artifacts/components/publish-artifact-dialog"
import { artifactTypeLabel, hasFullSizeView, publicationLabel } from "@/features/artifacts/format"
import type { Artifact, PlatformArtifact } from "@/features/artifacts/types"
import { WidgetHomeButton } from "@/features/home/components/widget-home-button"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { canEditWorkspace } from "@/features/workspaces/permissions"
import { getErrorMessage } from "@/lib/api/errors"
import { formatDateTime, pluralize } from "@/lib/format"
import { openSignedResource } from "@/lib/open-signed-resource"

export function ArtifactDetail({
  artifactId,
  isSuperAdmin = false,
  management = false,
  openEditor = false,
}: {
  artifactId: string
  isSuperAdmin?: boolean
  management?: boolean
  openEditor?: boolean
}) {
  const { workspace } = useActiveWorkspace()
  const detailOptions = management ? platformArtifactQueryOptions : artifactQueryOptions
  const contentOptions = management
    ? platformArtifactVersionContentQueryOptions
    : artifactVersionContentQueryOptions
  const [{ data: artifact }] = useSuspenseQueries({ queries: [detailOptions(artifactId)] })
  const [selectedVersionId, setSelectedVersionId] = useState(artifact.current_version_id)
  const [error, setError] = useState<string | null>(null)
  const [showsUses, setShowsUses] = useState(false)
  const usesId = useId()
  // A refetch can drop a version from view, so fall back before requesting its content.
  const selectedVersion =
    artifact.versions.find((version) => version.id === selectedVersionId) ?? artifact.versions[0]
  const activeVersionId = selectedVersion?.id ?? artifact.current_version_id
  // Two lists, not one: the selected version is usually the current one, and a list can't hold
  // the same query twice.
  const [{ data: selectedContent }] = useSuspenseQueries({
    queries: [contentOptions(artifact.id, activeVersionId)],
  })
  const [{ data: currentContent }] = useSuspenseQueries({
    queries: [contentOptions(artifact.id, artifact.current_version_id)],
  })
  const currentVersion = artifact.versions.find(
    (version) => version.id === artifact.current_version_id
  )
  const isPlatform = artifact.scope === "platform"
  // Agents write widgets, and one works only inside the app.
  const isWidget = artifact.artifact_type === "widget"
  const isCurrent = activeVersionId === artifact.current_version_id
  const editableContent = artifact.can_edit && !isWidget ? selectedContent.content : null
  const canCopy =
    isPlatform && artifact.is_published && canEditWorkspace(workspace.current_user_role)
  // A version that shows live data works only inside the app: no share link, no copy for every
  // workspace, and no tab of its own.
  const liveSources =
    artifact.artifact_type === "html" ? (selectedVersion?.live_settings?.sources ?? null) : null
  const liveActions = liveSources ? (selectedVersion?.live_settings?.actions ?? []) : []
  const liveModelCalls = liveSources ? (selectedVersion?.live_settings?.model_calls ?? []) : []
  const usesSomething =
    Boolean(liveSources?.length) || liveActions.length > 0 || liveModelCalls.length > 0
  const canManageShares =
    !isPlatform && !isWidget && !artifact.is_live && canEditWorkspace(workspace.current_user_role)
  // Drafts under review have no signed view to frame or open.
  const hasSignedView = !isWidget && liveSources === null && (!isPlatform || artifact.is_published)
  const canShowFullSize = !management && hasFullSizeView(artifact.artifact_type)
  const versionCount = artifact.versions.length

  async function openInNewTab() {
    setError(null)
    try {
      await openSignedResource(async () => {
        const grant = await createArtifactViewUrl(artifact.id, activeVersionId)
        return grant.url
      })
    } catch (openError) {
      setError(getErrorMessage(openError))
    }
  }

  return (
    <div className="flex h-full flex-col gap-3">
      <header className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-2">
        <div className="flex min-w-0 flex-1 basis-64 items-center gap-2">
          <Link
            aria-label="All Artifacts"
            className={buttonVariants({ size: "icon-sm", variant: "ghost" })}
            search={isPlatform ? { scope: "platform" } : {}}
            to="/artifacts"
          >
            <ArrowLeftIcon />
          </Link>
          <h1
            className="font-heading min-w-0 truncate text-xl font-semibold tracking-tight"
            title={artifact.title}
          >
            {artifact.title}
          </h1>
          {isPlatform ? null : <ArtifactBadges artifact={artifact} />}
        </div>
        <div className="flex flex-wrap items-start gap-2">
          <ArtifactVersionSelector
            currentVersionId={artifact.current_version_id}
            onValueChange={setSelectedVersionId}
            value={activeVersionId}
            versions={artifact.versions}
          />
          {artifact.can_edit && selectedVersion && !isCurrent ? (
            <ArtifactRestoreButton
              artifact={artifact}
              onError={setError}
              onRestored={(restored) => {
                setSelectedVersionId(restored.current_version_id)
              }}
              version={selectedVersion}
            />
          ) : null}
          {isWidget && !management ? <WidgetHomeButton artifactId={artifact.id} /> : null}
          {canManageShares ? (
            <ArtifactShareDialog
              artifactId={artifact.id}
              currentVersionNumber={currentVersion?.revision_number ?? versionCount}
            />
          ) : null}
          {editableContent !== null ? (
            <ArtifactEditDialog
              artifact={artifact}
              content={editableContent}
              defaultOpen={openEditor}
              onSaved={(saved) => {
                setSelectedVersionId(saved.current_version_id)
              }}
            />
          ) : null}
          {canCopy ? (
            <CopyArtifactButton
              artifact={artifact}
              key={`copy:${activeVersionId}`}
              versionId={activeVersionId}
            />
          ) : null}
          {!isPlatform &&
          !isWidget &&
          liveSources === null &&
          isSuperAdmin &&
          selectedVersion &&
          selectedContent.content !== null ? (
            <PublishArtifactDialog
              artifact={artifact}
              content={selectedContent}
              version={selectedVersion}
            />
          ) : null}
          {isPlatform && artifact.can_manage_platform ? (
            <PlatformArtifactActions
              artifact={artifact}
              currentVersionNumber={currentVersion?.revision_number ?? versionCount}
            />
          ) : null}
          {canShowFullSize ? (
            <Link
              className={buttonVariants({ size: "sm", variant: "outline" })}
              params={{ artifactId: artifact.id }}
              search={isCurrent ? {} : { version: activeVersionId }}
              to="/artifacts/$artifactId/view"
            >
              <Maximize2Icon data-icon="inline-start" />
              Full Size
            </Link>
          ) : null}
          {hasSignedView ? (
            <DropdownMenu>
              <DropdownMenuTrigger
                render={
                  <Button aria-label="More actions" size="icon-sm" type="button" variant="ghost">
                    <EllipsisIcon />
                  </Button>
                }
              />
              <DropdownMenuContent align="end">
                <DropdownMenuItem
                  onClick={() => {
                    void openInNewTab()
                  }}
                >
                  <ExternalLinkIcon />
                  Open In New Tab
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          ) : null}
        </div>
      </header>
      {isPlatform ? (
        <p className="text-muted-foreground flex shrink-0 flex-wrap items-center gap-2 text-sm">
          <ArtifactBadges artifact={artifact} />
          {platformNotice(artifact, canCopy, workspace.name)}
        </p>
      ) : null}
      {error ? (
        <p className="text-destructive shrink-0 text-sm" role="alert">
          {error}
        </p>
      ) : null}
      <div className="flex min-h-96 flex-1 flex-col">
        <ArtifactPreviewFrame
          artifactId={artifact.id}
          artifactType={artifact.artifact_type}
          content={selectedContent}
          fill
          management={management}
          title={`${artifact.title} preview`}
          versionId={activeVersionId}
        />
      </div>
      <p className="text-muted-foreground flex shrink-0 flex-wrap items-center gap-x-1.5 text-xs">
        <span>{artifactTypeLabel(artifact.artifact_type)}</span>
        <ArtifactOrigin artifact={artifact} />
        <span aria-hidden="true">·</span>
        <span>
          {isCurrent || !selectedVersion
            ? `Updated ${formatDateTime(artifact.updated_at)}`
            : `Version ${String(selectedVersion.revision_number)} from ${formatDateTime(selectedVersion.created_at)}`}
        </span>
        <span aria-hidden="true">·</span>
        <span>
          {String(versionCount)} {pluralize(versionCount, "version")}
        </span>
        {usesSomething ? (
          <>
            <span aria-hidden="true">·</span>
            <Button
              aria-controls={usesId}
              aria-expanded={showsUses}
              className="h-auto p-0 text-xs"
              onClick={() => {
                setShowsUses(!showsUses)
              }}
              type="button"
              variant="link"
            >
              What This Uses
            </Button>
          </>
        ) : null}
      </p>
      {usesSomething && showsUses ? (
        <div className="max-w-2xl shrink-0 pb-2" id={usesId}>
          <WidgetSourceList
            actions={liveActions}
            modelCalls={liveModelCalls}
            openIn="this Artifact"
            sources={liveSources ?? []}
          />
        </div>
      ) : null}
      {!isCurrent && selectedContent.content !== null && currentContent.content !== null ? (
        <section className="grid shrink-0 gap-3 pb-6">
          <h2 className="font-heading text-lg font-medium">Changes From Current</h2>
          <RevisionDiff
            leftContent={currentContent.content}
            leftLabel="Current"
            rightContent={selectedContent.content}
            rightLabel={`Version ${String(selectedVersion?.revision_number ?? "")}`}
          />
        </section>
      ) : null}
    </div>
  )
}

// Names the agent that made a workspace artifact, with a link to the conversation it came from.
function ArtifactOrigin({ artifact }: { artifact: Artifact | PlatformArtifact }) {
  const { data: agents } = useQuery({
    ...agentsQueryOptions({ includeInactive: true, limit: 100 }),
    enabled: artifact.agent_id !== null,
  })
  if (artifact.scope === "platform" || (!artifact.agent_id && !artifact.conversation_id)) {
    return null
  }
  const agentName = agents?.agents.find((agent) => agent.id === artifact.agent_id)?.name
  return (
    <>
      <span aria-hidden="true">·</span>
      <span>
        {artifact.agent_id ? `Made by ${agentName ?? "an agent"}` : "Made"}
        {artifact.conversation_id ? (
          <>
            {" in "}
            <Link
              className="text-link underline-offset-4 hover:underline"
              params={{ conversationId: artifact.conversation_id }}
              to="/conversations/$conversationId"
            >
              this conversation
            </Link>
          </>
        ) : null}
      </span>
    </>
  )
}

function platformNotice(
  artifact: Artifact | PlatformArtifact,
  canCopy: boolean,
  workspaceName: string
) {
  const publication = publicationLabel(artifact)
  if (publication) {
    return publication === "Withdrawn"
      ? "Withdrawn from every workspace. Publish it to make the current version available again."
      : "Not yet available in other workspaces. Publish it to make the current version available."
  }
  if (!artifact.can_edit) {
    return "Available in every workspace. Ask a workspace editor to make a workspace copy for changes."
  }
  return canCopy
    ? `Available in every workspace. An edit or restore updates it everywhere. Make a workspace copy for changes that stay in ${workspaceName}.`
    : "Available in every workspace. An edit or restore updates it everywhere."
}
