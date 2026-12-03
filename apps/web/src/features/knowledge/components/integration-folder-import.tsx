// apps/web/src/features/knowledge/components/integration-folder-import.tsx

import { useId, type SyntheticEvent } from "react"
import { ArrowLeftIcon, FolderIcon } from "lucide-react"

import { FormAlerts } from "@/components/forms/form-alerts"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { Switch } from "@/components/ui/switch"
import { PrivacyField } from "@/features/knowledge/components/privacy-field"
import type { KbIntegrationSourceSearchResult } from "@/features/knowledge/types"

export function IntegrationFolderImport({
  container,
  error,
  errorTitle,
  isPending,
  isPrivate,
  keepInSync,
  onBack,
  onIsPrivateChange,
  onKeepInSyncChange,
  onRecursiveChange,
  onSubmit,
  recursive,
}: {
  container: KbIntegrationSourceSearchResult
  error: string | null
  errorTitle: string
  isPending: boolean
  isPrivate: boolean
  keepInSync: boolean
  onBack: () => void
  onIsPrivateChange: (isPrivate: boolean) => void
  onKeepInSyncChange: (keepInSync: boolean) => void
  onRecursiveChange: (recursive: boolean) => void
  onSubmit: (event: SyntheticEvent<HTMLFormElement>) => void
  recursive: boolean
}) {
  const recursiveId = useId()
  const keepInSyncId = useId()
  return (
    <form className="flex min-h-0 min-w-0 flex-col gap-4" onSubmit={onSubmit}>
      <FormAlerts error={error} errorTitle={errorTitle} validationEntries={[]} />
      <div className="flex min-w-0 items-center gap-3">
        <FolderIcon aria-hidden className="text-muted-foreground size-5 shrink-0" />
        <p className="min-w-0 flex-1 truncate font-medium">{container.title}</p>
      </div>
      <p className="text-muted-foreground text-sm">
        Each supported file becomes its own document and stays up to date. The import runs in the
        background, and a notification tells you when it finishes.
        {keepInSync ? null : " A large folder can take more than one import."}
      </p>
      <div className="flex items-center justify-between gap-4">
        <div className="grid gap-0.5">
          <Label htmlFor={recursiveId}>Include Subfolders</Label>
          <p className="text-muted-foreground text-xs">
            {recursive
              ? "Files in folders inside this one too."
              : "Only files directly in this folder."}
          </p>
        </div>
        <Switch
          checked={recursive}
          disabled={isPending}
          id={recursiveId}
          onCheckedChange={onRecursiveChange}
        />
      </div>
      <div className="flex items-center justify-between gap-4">
        <div className="grid gap-0.5">
          <Label htmlFor={keepInSyncId}>Add New Files Automatically</Label>
          <p className="text-muted-foreground text-xs">
            {keepInSync
              ? "New files added to this folder are imported automatically."
              : "Imports the files in this folder now, once."}
          </p>
        </div>
        <Switch
          checked={keepInSync}
          disabled={isPending}
          id={keepInSyncId}
          onCheckedChange={onKeepInSyncChange}
        />
      </div>
      <PrivacyField
        checked={isPrivate}
        onCheckedChange={onIsPrivateChange}
        sharedDescription="Anyone in this workspace can search these documents."
      />
      <div className="flex items-center justify-between gap-2">
        <Button
          className="-ml-2"
          disabled={isPending}
          onClick={onBack}
          type="button"
          variant="ghost"
        >
          <ArrowLeftIcon data-icon="inline-start" />
          Back
        </Button>
        <Button disabled={isPending} type="submit">
          {isPending ? "Starting…" : "Import Folder"}
        </Button>
      </div>
    </form>
  )
}
