// apps/web/src/features/brand-kits/api/save-brand-kit.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

import { invalidateBrandKitQueries } from "@/features/brand-kits/api/list-brand-kits"
import type { BrandKit, BrandKitPayload } from "@/features/brand-kits/types"
import { apiRequest } from "@/lib/api/client"

// A kit ID updates that kit, "master" replaces the master kit, and no ID creates a kit.
type SaveBrandKitInput = { kitId: string | null; payload: BrandKitPayload }

async function saveBrandKit({ kitId, payload }: SaveBrandKitInput) {
  if (kitId === "master") {
    return apiRequest<BrandKit>("/brand-kits/platform", { body: payload, method: "PUT" })
  }
  if (kitId) {
    return apiRequest<BrandKit>(`/brand-kits/${kitId}`, { body: payload, method: "PATCH" })
  }
  return apiRequest<BrandKit>("/brand-kits/", { body: payload, method: "POST" })
}

export function useSaveBrandKitMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: saveBrandKit,
    onSuccess: async () => {
      await invalidateBrandKitQueries(queryClient)
    },
  })
}
