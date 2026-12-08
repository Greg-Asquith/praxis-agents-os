// apps/web/src/features/brand-kits/api/move-brand-kit.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

import { invalidateBrandKitQueries } from "@/features/brand-kits/api/list-brand-kits"
import type { BrandKit } from "@/features/brand-kits/types"
import { apiRequest } from "@/lib/api/client"

async function moveBrandKit({ kitId, workspaceId }: { kitId: string; workspaceId: string }) {
  return apiRequest<BrandKit>(`/brand-kits/${kitId}/move`, {
    body: { workspace_id: workspaceId },
    method: "POST",
  })
}

export function useMoveBrandKitMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: moveBrandKit,
    onSuccess: async () => {
      await invalidateBrandKitQueries(queryClient)
    },
  })
}
