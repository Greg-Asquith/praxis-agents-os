// apps/web/src/features/brand-kits/components/brand-guide-dialog.tsx

import { useRef, useState } from "react"
import { useMutation, useQuery } from "@tanstack/react-query"
import { FileTextIcon, UploadIcon } from "lucide-react"

import { DebouncedSearchInput } from "@/components/forms/debounced-search-input"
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
import { filesQueryOptions } from "@/features/files/api/list-files"
import { getErrorMessage } from "@/lib/api/errors"
import { uploadWorkspaceFile } from "@/lib/api/workspace-file-upload"
import { cn } from "@/lib/utils"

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
  const inputRef = useRef<HTMLInputElement | null>(null)
  const createMutation = useCreateBrandKitFromGuideMutation()
  const upload = useMutation({
    mutationFn: (file: File) => uploadWorkspaceFile(file, setProgress),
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

  async function uploadGuide(files: FileList | null) {
    const file = files?.[0]
    if (!file) return
    setError(null)
    try {
      choose(await upload.mutateAsync(file))
    } catch (uploadError) {
      setError(getErrorMessage(uploadError))
    } finally {
      setProgress(null)
      if (inputRef.current) inputRef.current.value = ""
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
            Praxis reads the colours, fonts, voice, and rules from a PDF or PowerPoint brand guide
            into a draft kit. You check the draft and add the logos before agents use it.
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
            <input
              accept={`${PDF},${POWERPOINT},.pdf,.pptx`}
              aria-label="Choose a Brand Guide"
              className="sr-only"
              onChange={(event) => {
                void uploadGuide(event.currentTarget.files)
              }}
              ref={inputRef}
              type="file"
            />
            <Button
              disabled={pending}
              onClick={() => {
                inputRef.current?.click()
              }}
              type="button"
              variant="secondary"
            >
              <UploadIcon data-icon="inline-start" />
              {progress !== null
                ? `Uploading ${String(Math.round(progress * 100))}%`
                : upload.isPending
                  ? "Uploading"
                  : "Upload Guide"}
            </Button>
            <DebouncedSearchInput
              ariaLabel="Search Files"
              onChange={setSearch}
              placeholder="Or search Files for a guide"
              value={search}
            />
            <div className="flex max-h-48 flex-col gap-1 overflow-y-auto">
              {filesQuery.isPending ? (
                <p className="text-muted-foreground px-1 text-sm">Loading Files…</p>
              ) : guides.length === 0 ? (
                <p className="text-muted-foreground px-1 text-sm">No PDF or PowerPoint Files.</p>
              ) : (
                guides.map((file) => (
                  <button
                    aria-pressed={guide?.id === file.id}
                    className={cn(
                      "hover:bg-muted focus-visible:ring-ring flex items-center gap-2 rounded-md p-1.5 text-left text-sm outline-none focus-visible:ring-2",
                      guide?.id === file.id && "bg-muted font-medium"
                    )}
                    key={file.id}
                    onClick={() => {
                      choose(file)
                    }}
                    type="button"
                  >
                    <FileTextIcon className="text-muted-foreground size-4 shrink-0" />
                    <span className="truncate">{file.name}</span>
                  </button>
                ))
              )}
            </div>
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
