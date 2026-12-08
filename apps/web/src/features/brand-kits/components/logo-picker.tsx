// apps/web/src/features/brand-kits/components/logo-picker.tsx

import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { ImagePlusIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  Popover,
  PopoverContent,
  PopoverDescription,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from "@/components/ui/popover"
import { filesQueryKeys, filesQueryOptions } from "@/features/files/api/list-files"
import { platformFilesQueryOptions } from "@/features/files/api/platform-list-files"
import { platformUploadFileMutationOptions } from "@/features/files/api/platform-upload-file"
import { FileChoiceList } from "@/features/files/components/file-choice-list"
import type { WorkspaceFile } from "@/features/files/types"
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
  const queryClient = useQueryClient()
  const platformUpload = useMutation(platformUploadFileMutationOptions(queryClient))
  const workspaceUpload = useMutation({
    mutationFn: (file: File) => uploadWorkspaceFile(file),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: filesQueryKeys.all })
    },
  })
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
        <FileChoiceList
          accept={LOGO_ACCEPT}
          emptyText="No images found."
          files={images}
          inputLabel="Choose a Logo Image"
          isError={filesQuery.isError}
          isPending={filesQuery.isPending}
          isUploading={upload.isPending}
          loadingText="Loading images…"
          onChoose={pick}
          onSearchChange={setSearch}
          onUpload={async (file) => {
            pick(await upload.mutateAsync(file))
          }}
          search={search}
          searchLabel="Search Images"
          searchPlaceholder="Search images"
          uploadLabel="Upload Image"
        />
      </PopoverContent>
    </Popover>
  )
}
