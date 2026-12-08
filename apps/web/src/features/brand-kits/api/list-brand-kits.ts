// apps/web/src/features/brand-kits/api/list-brand-kits.ts

import { queryOptions, type QueryClient } from "@tanstack/react-query"

import type { BrandKitListResponse } from "@/features/brand-kits/types"
import { apiRequest } from "@/lib/api/client"
import { createWorkspaceScopedQueryKeys } from "@/lib/workspace"

export const brandKitsQueryKeys = createWorkspaceScopedQueryKeys("brand-kits")

export function brandKitsQueryOptions() {
  return queryOptions({
    queryKey: brandKitsQueryKeys.list({}),
    queryFn: () => apiRequest<BrandKitListResponse>("/brand-kits/"),
    staleTime: 30_000,
    refetchInterval: (query) =>
      query.state.data?.kits.some((kit) => kit.extraction_status === "reading") ? 4_000 : false,
  })
}

export async function invalidateBrandKitQueries(queryClient: QueryClient) {
  await queryClient.invalidateQueries({ queryKey: brandKitsQueryKeys.all })
}
