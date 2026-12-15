// apps/web/src/features/brand-kits/components/brand-guide-dialog.tsx

import { appConfig } from "@/config/app"
import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { FileTextIcon } from "lucide-react"

import { FormAlerts } from "@/components/forms/form-alerts"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { useCreateBrandKitFromGuideMutation } from "@/features/brand-kits/api/create-brand-kit-from-guide"
import { filesQueryKeys, filesQueryOptions } from "@/features/files/api/list-files"
import { FileChoiceList } from "@/features/files/components/file-choice-list"
import { getErrorMessage } from "@/lib/api/errors"
import { uploadWorkspaceFile } from "@/lib/api/workspace-file-upload"

const PDF = "application/pdf"
const POWERPOINT = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
const GUIDE_TYPES = new Set([PDF, POWERPOINT])

type Guide = { id: string; name: string }

export function BrandGuideDialog({ onOpenChange }: { onOpenChange: (open: boolean) => void }) {
  const [guide, setGuide] = useState<Guide | null>(null)
  const [name, setName] = useState("")
  const [search, setSearch] = useState("")
  const [progress, setProgress] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const queryClient = useQueryClient()
  const createMutation = useCreateBrandKitFromGuideMutation()
  const upload = useMutation({
    mutationFn: (file: File) => uploadWorkspaceFile(file, setProgress),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: filesQueryKeys.all })
    },
  })
  const filesQuery = useQuery(
    filesQueryOptions({
      category: "ingestible_document",
      scope: "workspace",
      ...(search ? { search } : {}),
    })
  )
  const guides = (filesQuery.data?.files ?? []).filter((file) => GUIDE_TYPES.has(file.content_type))
  const pending = upload.isPending || createMutation.isPending

  function choose(file: Guide) {
    setGuide(file)
    setError(null)
    if (!name.trim()) setName(file.name.replace(/\.[^.]+$/, ""))
  }

  // Upload errors show in the form's alert, so this never rejects.
  async function uploadGuide(file: File) {
    setError(null)
    try {
      choose(await upload.mutateAsync(file))
    } catch (uploadError) {
      setError(getErrorMessage(uploadError))
    } finally {
      setProgress(null)
    }
  }

  async function submit() {
    setError(null)
    if (!guide) {
      setError("Choose a brand guide.")
      return
    }
    if (!name.trim()) {
      setError("Enter the brand's name.")
      return
    }
    try {
      await createMutation.mutateAsync({ name: name.trim(), fileId: guide.id })
      onOpenChange(false)
    } catch (createError) {
      setError(getErrorMessage(createError))
    }
  }

  return (
    <Dialog onOpenChange={onOpenChange} open>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Create From Brand Guide</DialogTitle>
          <DialogDescription>
            {appConfig.shortName} reads the colours, fonts, voice, and rules from a PDF or
            PowerPoint brand guide into a draft kit. You check the draft and add the logos before
            agents use it.
          </DialogDescription>
        </DialogHeader>

        <form
          className="flex min-w-0 flex-col gap-4"
          id="brand-guide-form"
          noValidate
          onSubmit={(event) => {
            event.preventDefault()
            void submit()
          }}
        >
          <FormAlerts error={error} errorTitle="Brand guide not read" validationEntries={[]} />

          <Field>
            <FieldLabel>Brand Guide</FieldLabel>
            <FileChoiceList
              accept={`${PDF},${POWERPOINT},.pdf,.pptx`}
              disabled={pending}
              emptyText="No PDF or PowerPoint Files."
              files={guides}
              inputLabel="Choose a Brand Guide"
              isError={filesQuery.isError}
              isPending={filesQuery.isPending}
              isUploading={upload.isPending}
              listClassName="max-h-48"
              loadingText="Loading Files…"
              onChoose={choose}
              onSearchChange={setSearch}
              onUpload={uploadGuide}
              renderIcon={() => <FileTextIcon className="text-muted-foreground size-4 shrink-0" />}
              search={search}
              searchLabel="Search Files"
              searchPlaceholder="Or search Files for a guide"
              selectedId={guide?.id ?? null}
              uploadLabel="Upload Guide"
              uploadProgress={progress}
            />
            <FieldDescription>
              {guide ? `Reading ${guide.name}.` : "A PDF works best, because it keeps the colours."}
            </FieldDescription>
          </Field>

          <Field>
            <FieldLabel htmlFor="brand-guide-name">Brand Name</FieldLabel>
            <Input
              id="brand-guide-name"
              maxLength={100}
              onChange={(event) => {
                setName(event.currentTarget.value)
              }}
              placeholder="Acme"
              value={name}
            />
          </Field>
        </form>

        <DialogFooter>
          <Button
            disabled={pending}
            onClick={() => {
              onOpenChange(false)
            }}
            type="button"
            variant="outline"
          >
            Cancel
          </Button>
          <Button disabled={pending || !guide} form="brand-guide-form" type="submit">
            {createMutation.isPending ? "Starting" : "Read Guide"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
