// apps/web/src/features/brand-kits/api/create-brand-kit-from-guide.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

import { invalidateBrandKitQueries } from "@/features/brand-kits/api/list-brand-kits"
import type { BrandKit } from "@/features/brand-kits/types"
import { apiRequest } from "@/lib/api/client"

type CreateFromGuideInput = { name: string; fileId: string }

export function useCreateBrandKitFromGuideMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ name, fileId }: CreateFromGuideInput) =>
      apiRequest<BrandKit>("/brand-kits/from-guide", {
        body: { name, file_id: fileId },
        method: "POST",
      }),
    onSuccess: async () => {
      await invalidateBrandKitQueries(queryClient)
    },
  })
}
