// apps/web/src/features/knowledge/components/integration-import-dialog.tsx

import { useReducer, useState, type SyntheticEvent } from "react"

import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { ProviderMark } from "@/features/integrations/components/provider-mark"
import type { IntegrationConnection, IntegrationProvider } from "@/features/integrations/types"
import { useCreateDocumentFromIntegrationMutation } from "@/features/knowledge/api/create-document-from-integration"
import { useImportIntegrationContainerMutation } from "@/features/knowledge/api/import-integration-container"
import { IntegrationFolderImport } from "@/features/knowledge/components/integration-folder-import"
import {
  buildIntegrationImportPayload,
  integrationImportErrorMessage,
} from "@/features/knowledge/components/integration-import-form-model"
import { IntegrationImportReview } from "@/features/knowledge/components/integration-import-review"
import { IntegrationImportSourcePicker } from "@/features/knowledge/components/integration-import-source-picker"
import {
  createIntegrationImportWorkflowState,
  integrationImportWorkflowReducer,
} from "@/features/knowledge/components/integration-import-workflow"
import { getErrorMessage } from "@/lib/api/errors"
import type { FormValidationEntry } from "@/lib/forms"

export function IntegrationImportDialog({
  connections,
  onOpenChange,
  open,
  provider,
}: {
  connections: IntegrationConnection[]
  onOpenChange: (open: boolean) => void
  open: boolean
  provider: IntegrationProvider
}) {
  const [workflow, dispatch] = useReducer(
    integrationImportWorkflowReducer,
    undefined,
    createIntegrationImportWorkflowState
  )
  const [sourcePending, setSourcePending] = useState(false)
  const [validationEntries, setValidationEntries] = useState<FormValidationEntry[]>([])
  const [error, setError] = useState<string | null>(null)
  const createMutation = useCreateDocumentFromIntegrationMutation()
  const containerMutation = useImportIntegrationContainerMutation()
  const isPending = sourcePending || createMutation.isPending || containerMutation.isPending
  const errorTitle = `Couldn’t import from ${provider.display_name}`

  function chooseSource() {
    setValidationEntries([])
    setError(null)
    dispatch({ type: "choose-source" })
  }

  async function importSource(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!workflow.previewSelection) {
      return
    }
    const payload = buildIntegrationImportPayload({
      integrationResourceId: workflow.previewSelection.resourceId,
      isPrivate: workflow.isPrivate,
      source: workflow.previewSelection.preview.reference,
      title: workflow.title,
    })
    if (Array.isArray(payload)) {
      setValidationEntries(payload)
      return
    }
    setError(null)
    setValidationEntries([])
    try {
      await createMutation.mutateAsync(payload)
      onOpenChange(false)
    } catch (mutationError) {
      setError(integrationImportErrorMessage(getErrorMessage(mutationError)))
    }
  }

  async function importContainer(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!workflow.containerSelection) {
      return
    }
    setError(null)
    try {
      await containerMutation.mutateAsync({
        container: workflow.containerSelection.container.reference,
        integration_resource_id: workflow.containerSelection.resourceId,
        is_private: workflow.isPrivate,
        keep_in_sync: workflow.keepInSync,
        recursive: workflow.recursive,
        title: workflow.containerSelection.container.title.slice(0, 500),
      })
      onOpenChange(false)
    } catch (mutationError) {
      setError(integrationImportErrorMessage(getErrorMessage(mutationError)))
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(nextOpen) => {
        if (!isPending) {
          onOpenChange(nextOpen)
        }
      }}
    >
      <DialogContent className="max-h-[calc(100dvh-2rem)] min-w-0 overflow-x-hidden overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <ProviderMark providerKey={provider.provider_key} />
            Import from {provider.display_name}
          </DialogTitle>
        </DialogHeader>

        {workflow.previewSelection ? (
          <IntegrationImportReview
            error={error}
            errorTitle={errorTitle}
            isPending={createMutation.isPending}
            isPrivate={workflow.isPrivate}
            onBack={chooseSource}
            onIsPrivateChange={(isPrivate) => {
              dispatch({ isPrivate, type: "set-private" })
            }}
            onSubmit={(event) => void importSource(event)}
            onTitleChange={(title) => {
              dispatch({ title, type: "rename" })
            }}
            preview={workflow.previewSelection.preview}
            providerName={provider.display_name}
            title={workflow.title}
            validationEntries={validationEntries}
          />
        ) : null}
        {workflow.containerSelection ? (
          <IntegrationFolderImport
            container={workflow.containerSelection.container}
            error={error}
            errorTitle={errorTitle}
            isPending={containerMutation.isPending}
            isPrivate={workflow.isPrivate}
            keepInSync={workflow.keepInSync}
            onBack={chooseSource}
            onIsPrivateChange={(isPrivate) => {
              dispatch({ isPrivate, type: "set-private" })
            }}
            onKeepInSyncChange={(keepInSync) => {
              dispatch({ keepInSync, type: "set-keep-in-sync" })
            }}
            onRecursiveChange={(recursive) => {
              dispatch({ recursive, type: "set-recursive" })
            }}
            onSubmit={(event) => void importContainer(event)}
            recursive={workflow.recursive}
          />
        ) : null}
        {/* Stays mounted during review so Back returns to the same place. */}
        <div
          className={
            workflow.previewSelection || workflow.containerSelection ? "hidden" : "contents"
          }
        >
          <IntegrationImportSourcePicker
            connections={connections}
            errorTitle={errorTitle}
            isPrivate={workflow.isPrivate}
            onContainerSelected={(selection) => {
              dispatch({ selection, type: "import-container" })
            }}
            onPendingChange={setSourcePending}
            onPreviewLoaded={(selection) => {
              dispatch({ selection, type: "review" })
            }}
            open={open}
            provider={provider}
          />
        </div>
      </DialogContent>
    </Dialog>
  )
}
