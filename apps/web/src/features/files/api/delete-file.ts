// apps/web/src/features/files/api/delete-file.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

import { filesQueryKeys } from "./list-files"
import { platformFilesQueryKeys } from "./platform-list-files"
import type { WorkspaceFile } from "../types"
import { apiRequestNoContent } from "@/lib/api/client"

type DeleteFileInput = {
  fileId: string
  scope?: WorkspaceFile["scope"]
}

async function deleteFile({ fileId, scope = "workspace" }: DeleteFileInput) {
  const path = scope === "platform" ? `/files/platform/${fileId}` : `/files/${fileId}`
  return apiRequestNoContent(path, { method: "DELETE" })
}

export function useDeleteFileMutation() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: deleteFile,
    onSuccess: async (_result, { fileId }) => {
      queryClient.removeQueries({ queryKey: filesQueryKeys.detail(fileId) })
      queryClient.removeQueries({ queryKey: filesQueryKeys.revisions(fileId) })
      queryClient.removeQueries({ queryKey: filesQueryKeys.revisionContents(fileId) })
      queryClient.removeQueries({ queryKey: platformFilesQueryKeys.detail(fileId) })
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: filesQueryKeys.lists() }),
        queryClient.invalidateQueries({ queryKey: filesQueryKeys.folders() }),
        queryClient.invalidateQueries({ queryKey: platformFilesQueryKeys.lists() }),
      ])
    },
  })
}
