// apps/web/src/features/files/components/file-choice-list.tsx

import { useRef, useState, type ReactNode } from "react"
import { UploadIcon } from "lucide-react"

import { DebouncedSearchInput } from "@/components/forms/debounced-search-input"
import { Button } from "@/components/ui/button"
import { FileThumbnail } from "@/features/files/components/file-thumbnail"
import type { WorkspaceFile } from "@/features/files/types"
import { getErrorMessage } from "@/lib/api/errors"
import { cn } from "@/lib/utils"

type FileChoiceListProps = {
  accept: string
  inputLabel: string
  uploadLabel: string
  // A rejection shows under the button. Resolve after handling an error elsewhere.
  onUpload: (file: File) => Promise<void>
  isUploading: boolean
  // A fraction from 0 to 1 while the upload reports progress.
  uploadProgress?: number | null
  disabled?: boolean
  search: string
  onSearchChange: (search: string) => void
  searchLabel: string
  searchPlaceholder: string
  files: WorkspaceFile[]
  isPending: boolean
  isError: boolean
  loadingText: string
  emptyText: string
  selectedId?: string | null
  onChoose: (file: WorkspaceFile) => void
  listClassName?: string
  // Replaces the File's thumbnail.
  renderIcon?: (file: WorkspaceFile) => ReactNode
}

// Upload a file or choose one from Files. The caller owns the queries and the wrapper.
export function FileChoiceList({
  accept,
  inputLabel,
  uploadLabel,
  onUpload,
  isUploading,
  uploadProgress = null,
  disabled = false,
  search,
  onSearchChange,
  searchLabel,
  searchPlaceholder,
  files,
  isPending,
  isError,
  loadingText,
  emptyText,
  selectedId,
  onChoose,
  listClassName,
  renderIcon,
}: FileChoiceListProps) {
  const inputRef = useRef<HTMLInputElement | null>(null)
  const [uploadError, setUploadError] = useState<string | null>(null)

  async function upload(file: File | undefined) {
    if (!file) return
    setUploadError(null)
    try {
      await onUpload(file)
    } catch (error) {
      setUploadError(getErrorMessage(error))
    } finally {
      if (inputRef.current) inputRef.current.value = ""
    }
  }

  return (
    <>
      <input
        accept={accept}
        aria-label={inputLabel}
        className="sr-only"
        onChange={(event) => {
          void upload(event.currentTarget.files?.[0])
        }}
        ref={inputRef}
        type="file"
      />
      <Button
        disabled={disabled || isUploading}
        onClick={() => {
          inputRef.current?.click()
        }}
        type="button"
        variant="secondary"
      >
        <UploadIcon data-icon="inline-start" />
        {uploadProgress !== null
          ? `Uploading ${String(Math.round(uploadProgress * 100))}%`
          : isUploading
            ? "Uploading"
            : uploadLabel}
      </Button>
      {uploadError ? <p className="text-destructive text-sm">{uploadError}</p> : null}
      <DebouncedSearchInput
        ariaLabel={searchLabel}
        onChange={onSearchChange}
        placeholder={searchPlaceholder}
        value={search}
      />
      <div className={cn("flex max-h-64 flex-col gap-1 overflow-y-auto", listClassName)}>
        {isPending ? (
          <p className="text-muted-foreground px-1 text-sm">{loadingText}</p>
        ) : isError ? (
          <p className="text-destructive px-1 text-sm">
            Files couldn't be loaded. Try again in a moment.
          </p>
        ) : files.length === 0 ? (
          <p className="text-muted-foreground px-1 text-sm">{emptyText}</p>
        ) : (
          files.map((file) => (
            <button
              aria-pressed={selectedId === undefined ? undefined : selectedId === file.id}
              className={cn(
                "hover:bg-muted focus-visible:ring-ring flex items-center gap-2 rounded-md p-1.5 text-left text-sm outline-none focus-visible:ring-2",
                selectedId === file.id && "bg-muted font-medium"
              )}
              key={file.id}
              onClick={() => {
                onChoose(file)
              }}
              type="button"
            >
              {renderIcon ? renderIcon(file) : <FileThumbnail file={file} size="sm" />}
              <span className="truncate">{file.name}</span>
            </button>
          ))
        )}
      </div>
    </>
  )
}
