// apps/web/src/features/files/api/html-view.ts

import { queryOptions } from "@tanstack/react-query"

import { filesQueryKeys } from "./list-files"
import type { FileHtmlViewGrant } from "../types"
import { apiRequest } from "@/lib/api/client"
import { signedViewUrlQueryDefaults } from "@/lib/signed-view-url"

export function fileHtmlViewQueryOptions(fileId: string, revisionId: string) {
  return queryOptions({
    ...signedViewUrlQueryDefaults,
    queryKey: [...filesQueryKeys.detail(fileId), "html-view", revisionId] as const,
    queryFn: () =>
      apiRequest<FileHtmlViewGrant>(`/files/${fileId}/html-view`, {
        method: "POST",
        query: { revision_id: revisionId },
      }),
  })
}
