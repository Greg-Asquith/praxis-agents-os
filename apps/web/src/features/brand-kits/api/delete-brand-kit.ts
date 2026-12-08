// apps/web/src/features/brand-kits/api/delete-brand-kit.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

import { invalidateBrandKitQueries } from "@/features/brand-kits/api/list-brand-kits"
import type { BrandKit } from "@/features/brand-kits/types"
import { apiRequestNoContent } from "@/lib/api/client"

async function deleteBrandKit(kit: BrandKit) {
  const path = kit.scope === "platform" ? "/brand-kits/platform" : `/brand-kits/${kit.id}`
  return apiRequestNoContent(path, { method: "DELETE" })
}

export function useDeleteBrandKitMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: deleteBrandKit,
    onSuccess: async () => {
      await invalidateBrandKitQueries(queryClient)
    },
  })
}
