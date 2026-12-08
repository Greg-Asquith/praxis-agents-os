// apps/web/src/features/brand-kits/components/logo-picker.tsx

import { useRef, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { ImagePlusIcon, UploadIcon } from "lucide-react"

import { DebouncedSearchInput } from "@/components/forms/debounced-search-input"
import { Button } from "@/components/ui/button"
import {
  Popover,
  PopoverContent,
  PopoverDescription,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from "@/components/ui/popover"
import { filesQueryOptions } from "@/features/files/api/list-files"
import { platformFilesQueryOptions } from "@/features/files/api/platform-list-files"
import { platformUploadFileMutationOptions } from "@/features/files/api/platform-upload-file"
import { FileThumbnail } from "@/features/files/components/file-thumbnail"
import type { WorkspaceFile } from "@/features/files/types"
import { getErrorMessage } from "@/lib/api/errors"
import { uploadWorkspaceFile } from "@/lib/api/workspace-file-upload"

const LOGO_ACCEPT = "image/png,image/jpeg,image/webp"

type LogoPickerProps = {
  disabled: boolean
  // The master kit takes platform Files; every other kit takes this workspace's Files.
  platform: boolean
  onPick: (file: WorkspaceFile) => void
}

export function LogoPicker({ disabled, platform, onPick }: LogoPickerProps) {
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState("")
  const [error, setError] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement | null>(null)
  const queryClient = useQueryClient()
  const platformUpload = useMutation(platformUploadFileMutationOptions(queryClient))
  const workspaceUpload = useMutation({ mutationFn: (file: File) => uploadWorkspaceFile(file) })
  const upload = platform ? platformUpload : workspaceUpload
  const searchParam = search ? { search } : {}
  const workspaceFilesQuery = useQuery({
    ...filesQueryOptions({ category: "image", scope: "workspace", ...searchParam }),
    enabled: open && !platform,
  })
  const platformFilesQuery = useQuery({
    ...platformFilesQueryOptions({ limit: 50, ...searchParam }),
    enabled: open && platform,
  })
  const filesQuery = platform ? platformFilesQuery : workspaceFilesQuery
  const images = (filesQuery.data?.files ?? []).filter(
    (file) => file.category === "image" && (!platform || file.is_published)
  )

  function pick(file: WorkspaceFile) {
    onPick(file)
    setOpen(false)
  }

  async function uploadLogo(files: FileList | null) {
    const file = files?.[0]
    if (!file) return
    setError(null)
    try {
      pick(await upload.mutateAsync(file))
    } catch (uploadError) {
      setError(getErrorMessage(uploadError))
    } finally {
      if (inputRef.current) inputRef.current.value = ""
    }
  }

  return (
    <Popover onOpenChange={setOpen} open={open}>
      <PopoverTrigger
        render={<Button disabled={disabled} size="sm" type="button" variant="outline" />}
      >
        <ImagePlusIcon data-icon="inline-start" />
        Add Logo
      </PopoverTrigger>
      <PopoverContent align="end" className="w-[min(22rem,calc(100vw-1rem))] gap-3 p-3">
        <PopoverHeader>
          <PopoverTitle>Add Logo</PopoverTitle>
          <PopoverDescription>
            Upload a PNG, JPEG, or WebP image, or choose one from Files.
          </PopoverDescription>
        </PopoverHeader>
        <input
          accept={LOGO_ACCEPT}
          aria-label="Choose a Logo Image"
          className="sr-only"
          onChange={(event) => {
            void uploadLogo(event.currentTarget.files)
          }}
          ref={inputRef}
          type="file"
        />
        <Button
          disabled={upload.isPending}
          onClick={() => {
            inputRef.current?.click()
          }}
          type="button"
          variant="secondary"
        >
          <UploadIcon data-icon="inline-start" />
          {upload.isPending ? "Uploading" : "Upload Image"}
        </Button>
        {error ? <p className="text-destructive text-sm">{error}</p> : null}
        <DebouncedSearchInput
          ariaLabel="Search Images"
          onChange={setSearch}
          placeholder="Search images"
          value={search}
        />
        <div className="flex max-h-64 flex-col gap-1 overflow-y-auto">
          {filesQuery.isPending ? (
            <p className="text-muted-foreground px-1 text-sm">Loading images…</p>
          ) : images.length === 0 ? (
            <p className="text-muted-foreground px-1 text-sm">No images found.</p>
          ) : (
            images.map((file) => (
              <button
                className="hover:bg-muted focus-visible:ring-ring flex items-center gap-2 rounded-md p-1.5 text-left text-sm outline-none focus-visible:ring-2"
                key={file.id}
                onClick={() => {
                  pick(file)
                }}
                type="button"
              >
                <FileThumbnail file={file} size="sm" />
                <span className="truncate">{file.name}</span>
              </button>
            ))
          )}
        </div>
      </PopoverContent>
    </Popover>
  )
}
