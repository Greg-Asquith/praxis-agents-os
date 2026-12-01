// apps/web/src/features/knowledge/components/integration-import-review.tsx

import type { SyntheticEvent } from "react"
import { ArrowLeftIcon, ExternalLinkIcon, FileTextIcon } from "lucide-react"

import { FormAlerts } from "@/components/forms/form-alerts"
import { Button } from "@/components/ui/button"
import { Field, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { PrivacyField } from "@/features/knowledge/components/privacy-field"
import type { KbIntegrationSourcePreview } from "@/features/knowledge/types"
import type { FormValidationEntry } from "@/lib/forms"

export function IntegrationImportReview({
  error,
  errorTitle,
  isPending,
  isPrivate,
  onBack,
  onIsPrivateChange,
  onSubmit,
  onTitleChange,
  preview,
  providerName,
  title,
  validationEntries,
}: {
  error: string | null
  errorTitle: string
  isPending: boolean
  isPrivate: boolean
  onBack: () => void
  onIsPrivateChange: (isPrivate: boolean) => void
  onSubmit: (event: SyntheticEvent<HTMLFormElement>) => void
  onTitleChange: (title: string) => void
  preview: KbIntegrationSourcePreview
  providerName: string
  title: string
  validationEntries: readonly FormValidationEntry[]
}) {
  return (
    <form className="flex min-h-0 min-w-0 flex-col gap-4" onSubmit={onSubmit}>
      <FormAlerts error={error} errorTitle={errorTitle} validationEntries={validationEntries} />
      <div className="flex min-w-0 items-center gap-3">
        <FileTextIcon aria-hidden className="text-muted-foreground size-5 shrink-0" />
        <p className="min-w-0 flex-1 truncate font-medium">{preview.title}</p>
        <a
          className="text-link hover:text-primary flex shrink-0 items-center gap-1 text-[0.8rem]"
          href={preview.url}
          rel="noreferrer"
          target="_blank"
        >
          Open in {providerName}
          <ExternalLinkIcon aria-hidden className="size-3.5" />
        </a>
      </div>
      <p className="bg-muted/50 text-muted-foreground max-h-44 overflow-y-auto rounded-lg px-4 py-3 text-sm whitespace-pre-wrap">
        {preview.markdown_excerpt || "This source has no text to preview."}
      </p>
      <Field>
        <FieldLabel htmlFor="knowledge-integration-title">Title</FieldLabel>
        <Input
          disabled={isPending}
          id="knowledge-integration-title"
          maxLength={500}
          onChange={(event) => {
            onTitleChange(event.target.value)
          }}
          value={title}
        />
      </Field>
      <PrivacyField
        checked={isPrivate}
        onCheckedChange={onIsPrivateChange}
        sharedDescription="Anyone in this workspace can search this document."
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
          {isPending ? "Importing…" : "Import Document"}
        </Button>
      </div>
    </form>
  )
}
