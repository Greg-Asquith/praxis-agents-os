// apps/web/src/features/brand-kits/api/get-master-brand-kit.ts

import { queryOptions } from "@tanstack/react-query"

import { brandKitsQueryKeys } from "@/features/brand-kits/api/list-brand-kits"
import type { BrandKit } from "@/features/brand-kits/types"
import { apiRequest } from "@/lib/api/client"

// Super admins only: the master kit, including while it's a draft.
export function masterBrandKitQueryOptions() {
  return queryOptions({
    queryKey: [...brandKitsQueryKeys.workspace(), "master"] as const,
    queryFn: () => apiRequest<BrandKit | null>("/brand-kits/platform"),
    staleTime: 30_000,
  })
}
