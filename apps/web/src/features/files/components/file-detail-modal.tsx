// apps/web/src/features/files/components/file-detail-modal.tsx

import { appConfig } from "@/config/app"
import { Suspense, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import {
  DownloadIcon,
  ExternalLinkIcon,
  FolderInputIcon,
  PencilIcon,
  Trash2Icon,
} from "lucide-react"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { FileAttachButton } from "@/features/files/components/file-attach-button"
import { CopyFileButton } from "@/features/files/components/copy-file-button"
import { useActiveWorkspace } from "@/features/workspaces/components/use-active-workspace"
import { canEditWorkspace } from "@/features/workspaces/permissions"
import { ConfirmDialog } from "@/components/ui/confirm-dialog"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Skeleton } from "@/components/ui/skeleton"
import { useDeleteFileMutation } from "@/features/files/api/delete-file"
import { fileQueryOptions } from "@/features/files/api/get-file"
import { platformFileQueryOptions } from "@/features/files/api/platform-get-file"
import { PlatformFileReview } from "@/features/files/components/platform-file-review"
import { useRevisionContentQuery } from "@/features/files/api/get-revision-content"
import { useFileRevisionsQuery } from "@/features/files/api/list-file-revisions"
import { filePreviewQueryOptions } from "@/features/files/api/preview-file"
import { FileContentView } from "@/features/files/components/file-content-view"
import { FileRevisionsList } from "@/features/files/components/file-revisions-list"
import { AiGeneratedBadge, FileStatusBadge } from "@/features/files/components/file-status-badge"
import { RenameFileDialog } from "@/features/files/components/rename-file-dialog"
import { MoveFilesDialog } from "@/features/files/components/move-files-dialog"
import { openWorkspaceFile } from "@/features/files/file-actions"
import { fileCategoryLabel, videoSummary } from "@/features/files/format"
import { isFileProcessing } from "@/features/files/processing"
import type { FileFolder, WorkspaceFile } from "@/features/files/types"
import { ApiError, getErrorMessage } from "@/lib/api/errors"
import { formatBytes, formatDateTime } from "@/lib/format"

const EMPTY_FOLDERS: FileFolder[] = []

export function FileDetailModal({
  fileId,
  initialFile = null,
  open,
  onOpenChange,
  folders = EMPTY_FOLDERS,
  platformManagement = false,
}: {
  fileId: string | null
  initialFile?: WorkspaceFile | null
  open: boolean
  onOpenChange: (open: boolean) => void
  folders?: FileFolder[]
  platformManagement?: boolean
}) {
  if (!open || !fileId) {
    return null
  }

  if (platformManagement) {
    return (
      <PlatformFileDetailQuery
        key={fileId}
        fileId={fileId}
        folders={folders}
        onOpenChange={onOpenChange}
      />
    )
  }

  return (
    <FileDetailQuery
      key={fileId}
      fileId={fileId}
      folders={folders}
      initialFile={initialFile}
      onOpenChange={onOpenChange}
    />
  )
}

function PlatformFileDetailQuery({
  fileId,
  folders,
  onOpenChange,
}: {
  fileId: string
  folders: FileFolder[]
  onOpenChange: (open: boolean) => void
}) {
  const query = useQuery(platformFileQueryOptions(fileId))
  const [deleteError, setDeleteError] = useState<string | null>(null)
  if (query.error)
    return (
      <FileDetailErrorDialog
        error={query.error}
        onOpenChange={onOpenChange}
        onRetry={() => {
          void query.refetch()
        }}
      />
    )
  if (!query.data) return <FileDetailLoadingDialog onOpenChange={onOpenChange} />
  const file = query.data
  if (file.is_published && file.published_revision_id === file.current_revision_id) {
    return (
      <FileDetailQuery
        fileId={file.id}
        folders={folders}
        initialFile={file}
        onOpenChange={onOpenChange}
        platformManagement
      />
    )
  }
  return (
    <Dialog open onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] min-w-0 overflow-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle className="wrap-break-word">{file.name}</DialogTitle>
          <DialogDescription>
            {file.description ??
              "Platform files are shared across every workspace on this deployment."}
          </DialogDescription>
        </DialogHeader>
        <PlatformFileReview key={file.current_revision_id} file={file} />
        {deleteError ? <p className="text-destructive text-sm">{deleteError}</p> : null}
        <DialogFooter>
          <DeleteFileButton
            file={file}
            onDeleted={() => {
              onOpenChange(false)
            }}
            onError={setDeleteError}
          />
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function FileDetailQuery({
  fileId,
  folders,
  initialFile,
  onOpenChange,
  platformManagement = false,
}: {
  fileId: string
  folders: FileFolder[]
  initialFile: WorkspaceFile | null
  onOpenChange: (open: boolean) => void
  platformManagement?: boolean
}) {
  const [copiedFile, setCopiedFile] = useState<WorkspaceFile | null>(null)
  const initialData = copiedFile ?? initialFile
  const fileQuery = useQuery({
    ...fileQueryOptions(copiedFile?.id ?? fileId),
    ...(initialData ? { initialData } : {}),
    refetchOnMount: "always",
    staleTime: 0,
  })

  if (fileQuery.isPending) {
    return <FileDetailLoadingDialog onOpenChange={onOpenChange} />
  }
  if (fileQuery.error && !fileQuery.isFetching) {
    return (
      <FileDetailErrorDialog
        error={fileQuery.error}
        onOpenChange={onOpenChange}
        onRetry={() => {
          void fileQuery.refetch()
        }}
      />
    )
  }
  if (!fileQuery.data) {
    return <FileDetailLoadingDialog onOpenChange={onOpenChange} />
  }

  return (
    <FileDetailDialog
      key={fileQuery.data.id}
      file={fileQuery.data}
      folders={folders}
      onOpenChange={onOpenChange}
      onCopied={setCopiedFile}
      platformManagement={platformManagement}
    />
  )
}

function FileDetailDialog({
  onCopied,
  file,
  folders,
  onOpenChange,
  platformManagement,
}: {
  onCopied: (file: WorkspaceFile) => void
  file: WorkspaceFile
  folders: FileFolder[]
  onOpenChange: (open: boolean) => void
  platformManagement: boolean
}) {
  const { workspace } = useActiveWorkspace()
  const canEdit = canEditWorkspace(workspace.current_user_role)
  const isPlatform = file.scope === "platform"
  const canManage = canEdit && !isPlatform
  const canDelete = isPlatform ? platformManagement : canEdit
  const [error, setError] = useState<string | null>(null)
  const [renameDialogOpen, setRenameDialogOpen] = useState(false)
  const [moveDialogOpen, setMoveDialogOpen] = useState(false)

  async function handleOpen(forceDownload: boolean) {
    setError(null)
    try {
      await openWorkspaceFile({ fileId: file.id, name: file.name }, { forceDownload })
    } catch (downloadError) {
      setError(getErrorMessage(downloadError))
    }
  }

  return (
    <>
      <Dialog
        open
        onOpenChange={(open) => {
          onOpenChange(open)
        }}
      >
        <DialogContent className="max-h-[calc(100dvh-2rem)] min-w-0 grid-rows-[auto_minmax(0,1fr)_auto] gap-0 overflow-hidden p-0 sm:max-w-3xl">
          <DialogHeader className="min-w-0 overflow-hidden border-b p-5 pr-12">
            <div className="flex min-w-0 flex-col gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="outline">{fileCategoryLabel(file.category)}</Badge>
                {isPlatform ? <Badge variant="secondary">Platform</Badge> : null}
                {file.ai_generated ? <AiGeneratedBadge /> : null}
                {file.processing_status !== "ready" ? (
                  <FileStatusBadge status={file.processing_status} />
                ) : null}
              </div>
              <div className="min-w-0">
                <div className="flex max-w-full min-w-0 items-center gap-2">
                  <DialogTitle className="min-w-0 flex-1 truncate text-xl" title={file.name}>
                    {file.name}
                  </DialogTitle>
                  {canManage ? (
                    <Button
                      aria-label={`Rename ${file.name}`}
                      onClick={() => {
                        setRenameDialogOpen(true)
                      }}
                      size="icon-sm"
                      type="button"
                      variant="ghost"
                      className="shrink-0"
                    >
                      <PencilIcon />
                    </Button>
                  ) : null}
                </div>
                <DialogDescription className="mt-2">
                  {fileCategoryLabel(file.category)} ·{" "}
                  {file.video ? `${videoSummary(file.video)} · ` : null}
                  {formatBytes(file.size_bytes)} · Updated {formatDateTime(file.updated_at)}
                </DialogDescription>
                {file.description ? (
                  <p className="text-muted-foreground mt-2 text-sm wrap-break-word">
                    {file.description}
                  </p>
                ) : null}
                {!isPlatform ? (
                  <p className="text-muted-foreground mt-2 text-sm">
                    Folder: {file.folder_name ?? "Root"}
                  </p>
                ) : null}
              </div>
            </div>
          </DialogHeader>

          <div className="min-h-0 max-w-full min-w-0 space-y-6 overflow-auto p-5">
            {isPlatform ? (
              <Alert>
                <AlertTitle>Managed by platform admins</AlertTitle>
                <AlertDescription>
                  This file is available in every workspace. Make a workspace copy for independent
                  changes. Copies receive no later platform updates.
                </AlertDescription>
              </Alert>
            ) : null}
            {error ? <p className="text-destructive text-sm">{error}</p> : null}
            <Suspense fallback={<PreviewSkeleton />}>
              <FilePreview file={file} />
            </Suspense>
            <FileMetadata file={file} />
            <Suspense fallback={<FileHistorySkeleton file={file} />}>
              <FileHistory
                file={file}
                onRestored={() => {
                  setError(null)
                }}
              />
            </Suspense>
            <TechnicalDetails file={file} />
          </div>

          <DialogFooter className="m-0 min-w-0 flex-wrap rounded-none">
            <FileAttachButton file={file} />
            {isPlatform && canEdit ? (
              <CopyFileButton
                key={`${file.id}:${file.current_revision_id}`}
                file={file}
                onCopied={onCopied}
              />
            ) : null}
            {canManage ? (
              <Button
                onClick={() => {
                  setMoveDialogOpen(true)
                }}
                type="button"
                variant="outline"
              >
                <FolderInputIcon data-icon="inline-start" />
                Move to…
              </Button>
            ) : null}
            {canDelete ? (
              <DeleteFileButton
                file={file}
                onDeleted={() => {
                  onOpenChange(false)
                }}
                onError={setError}
              />
            ) : null}
            <Button
              onClick={() => {
                void handleOpen(true)
              }}
              type="button"
              variant="outline"
            >
              <DownloadIcon data-icon="inline-start" />
              Download
            </Button>
            <Button
              onClick={() => {
                void handleOpen(false)
              }}
              type="button"
              variant="outline"
            >
              <ExternalLinkIcon data-icon="inline-start" />
              View
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <RenameFileDialog
        file={canManage && renameDialogOpen ? file : null}
        onOpenChange={setRenameDialogOpen}
      />
      <MoveFilesDialog
        fileIds={[file.id]}
        folders={folders}
        open={canManage && moveDialogOpen}
        onOpenChange={setMoveDialogOpen}
      />
    </>
  )
}

function DeleteFileButton({
  file,
  onDeleted,
  onError,
}: {
  file: WorkspaceFile
  onDeleted: () => void
  onError: (message: string | null) => void
}) {
  const deleteMutation = useDeleteFileMutation()
  const [confirmOpen, setConfirmOpen] = useState(false)

  async function handleDelete() {
    onError(null)
    try {
      await deleteMutation.mutateAsync({ fileId: file.id, scope: file.scope })
      setConfirmOpen(false)
      onDeleted()
    } catch (deleteError) {
      onError(getErrorMessage(deleteError))
      setConfirmOpen(false)
    }
  }

  return (
    <>
      <Button
        disabled={deleteMutation.isPending}
        onClick={() => {
          setConfirmOpen(true)
        }}
        type="button"
        variant="destructive"
      >
        <Trash2Icon data-icon="inline-start" />
        {deleteMutation.isPending ? "Deleting" : "Delete"}
      </Button>
      <ConfirmDialog
        confirmIcon={<Trash2Icon data-icon="inline-start" />}
        confirmLabel="Delete File"
        confirmPendingLabel="Deleting"
        description={
          file.scope === "platform"
            ? `This deletes ${file.name} from every workspace.`
            : `This deletes ${file.name}.`
        }
        isPending={deleteMutation.isPending}
        onConfirm={handleDelete}
        onOpenChange={setConfirmOpen}
        open={confirmOpen}
        title="Delete file?"
      />
    </>
  )
}

function FileDetailLoadingDialog({ onOpenChange }: { onOpenChange: (open: boolean) => void }) {
  return (
    <Dialog open onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] gap-0 overflow-hidden p-0 sm:max-w-3xl">
        <DialogHeader className="border-b p-5 pr-12">
          <DialogTitle className="sr-only">Loading file</DialogTitle>
          <DialogDescription className="sr-only">
            Loading file details and preview.
          </DialogDescription>
          <Skeleton className="h-6 w-24" />
          <Skeleton className="mt-3 h-7 w-80 max-w-full" />
          <Skeleton className="mt-2 h-4 w-64 max-w-full" />
        </DialogHeader>
        <div className="space-y-5 p-5">
          <PreviewSkeleton />
          <Skeleton className="h-20 w-full rounded-lg" />
        </div>
      </DialogContent>
    </Dialog>
  )
}

function FileDetailErrorDialog({
  error,
  onOpenChange,
  onRetry,
}: {
  error: Error
  onOpenChange: (open: boolean) => void
  onRetry: () => void
}) {
  const missing = error instanceof ApiError && error.status === 404

  return (
    <Dialog open onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>
            {missing ? "File No Longer Available" : "File Couldn’t Be Loaded"}
          </DialogTitle>
          <DialogDescription>
            {missing
              ? "This file may have been deleted or withdrawn from the platform."
              : getErrorMessage(error)}
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button
            onClick={() => {
              onOpenChange(false)
            }}
            type="button"
            variant="outline"
          >
            Close
          </Button>
          {missing ? null : (
            <Button onClick={onRetry} type="button">
              Try Again
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function PreviewSkeleton() {
  return <Skeleton className="h-64 w-full rounded-lg" aria-label="Loading preview" />
}

function FileHistory({ file, onRestored }: { file: WorkspaceFile; onRestored: () => void }) {
  const { data: revisions } = useFileRevisionsQuery(file.id)

  return (
    <section className="space-y-3" aria-labelledby="file-history-heading">
      <FileHistoryHeading file={file} />
      <FileRevisionsList file={file} onRestored={onRestored} revisions={revisions.revisions} />
    </section>
  )
}

function FileHistorySkeleton({ file }: { file: WorkspaceFile }) {
  return (
    <section className="space-y-3" aria-labelledby="file-history-heading">
      <FileHistoryHeading file={file} />
      <Skeleton className="h-24 w-full rounded-lg" />
    </section>
  )
}

function FileHistoryHeading({ file }: { file: WorkspaceFile }) {
  return (
    <div>
      <h3 className="font-heading font-medium" id="file-history-heading">
        History
      </h3>
      <p className="text-muted-foreground mt-1 text-sm">
        {file.revision_count === 1 ? "1 version" : `${String(file.revision_count)} versions`}
      </p>
    </div>
  )
}

function FilePreview({ file }: { file: WorkspaceFile }) {
  if (isFileProcessing(file.processing_status)) {
    return (
      <p className="text-muted-foreground text-sm">
        {appConfig.shortName} is still preparing this file.
      </p>
    )
  }

  if (file.processing_status === "error") {
    return null
  }

  if (isSignedPreview(file)) {
    return <SignedMediaPreview file={file} />
  }

  if (file.category === "editable_text") {
    return <CurrentRevisionContent file={file} />
  }

  return (
    <p className="text-muted-foreground text-sm">
      Preview isn&apos;t available for this file type. Use View or Download.
    </p>
  )
}

function SignedMediaPreview({ file }: { file: WorkspaceFile }) {
  const previewQuery = useQuery(filePreviewQueryOptions(file.id))

  if (previewQuery.isPending) {
    return <PreviewSkeleton />
  }

  if (previewQuery.isError) {
    return <p className="text-muted-foreground text-sm">Preview is temporarily unavailable.</p>
  }

  const previewUrl = previewQuery.data.preview.url
  if (file.category === "image") {
    return (
      <div className="bg-muted/40 flex max-h-112 min-h-48 items-center justify-center overflow-hidden rounded-lg border p-3">
        <img alt={file.name} className="max-h-104 max-w-full object-contain" src={previewUrl} />
      </div>
    )
  }

  if (file.category === "video") {
    return (
      <video className="bg-muted/40 max-h-122 w-full rounded-lg border" controls src={previewUrl}>
        <track kind="captions" />
      </video>
    )
  }

  if (file.category === "audio") {
    return (
      <audio aria-label={`Play ${file.name}`} className="w-full" controls src={previewUrl}>
        <track kind="captions" />
      </audio>
    )
  }

  return (
    <object
      aria-label={`Preview of ${file.name}`}
      className="block h-96 max-w-full min-w-0 rounded-lg border"
      data={previewUrl}
      type="application/pdf"
    >
      <p className="text-muted-foreground p-4 text-sm">
        PDF preview isn&apos;t available. Use View or Download.
      </p>
    </object>
  )
}

function FileMetadata({ file }: { file: WorkspaceFile }) {
  return (
    <dl className="grid gap-3 rounded-lg border p-3 text-sm sm:grid-cols-2">
      <div>
        <dt className="text-muted-foreground text-xs">Created</dt>
        <dd className="mt-1">{formatDateTime(file.created_at)}</dd>
      </div>
      <div>
        <dt className="text-muted-foreground text-xs">Updated</dt>
        <dd className="mt-1">{formatDateTime(file.updated_at)}</dd>
      </div>
      {file.processing_error ? (
        <div className="sm:col-span-2">
          <dt className="text-muted-foreground text-xs">Processing error</dt>
          <dd className="text-destructive mt-1">{file.processing_error}</dd>
        </div>
      ) : null}
    </dl>
  )
}

function CurrentRevisionContent({ file }: { file: WorkspaceFile }) {
  const { data } = useRevisionContentQuery(file.id, file.current_revision_id)

  return (
    <FileContentView
      className="max-h-112"
      content={data.content}
      mediaType={file.content_type}
      name={file.name}
      revision={{ fileId: file.id, revisionId: file.current_revision_id }}
    />
  )
}

function TechnicalDetails({ file }: { file: WorkspaceFile }) {
  return (
    <details className="group rounded-lg border px-3 py-2 text-sm">
      <summary className="cursor-pointer font-medium select-none">Technical details</summary>
      <dl className="mt-3 grid gap-3 border-t pt-3">
        <div>
          <dt className="text-muted-foreground text-xs">Current version ID</dt>
          <dd className="mt-1 font-mono text-xs break-all">{file.current_revision_id}</dd>
        </div>
        <div>
          <dt className="text-muted-foreground text-xs">Content hash</dt>
          <dd className="mt-1 font-mono text-xs break-all">{file.content_hash}</dd>
        </div>
      </dl>
    </details>
  )
}

function isSignedPreview(file: WorkspaceFile) {
  return (
    file.category === "image" ||
    file.category === "video" ||
    file.category === "audio" ||
    file.content_type === "application/pdf"
  )
}
