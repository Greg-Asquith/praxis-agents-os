// apps/web/src/features/home/api/add-home-widget.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

import {
  homeWidgetQueryKeys,
  homeWidgetsMutationScope,
  storeHomeWidgets,
} from "@/features/home/api/list-home-widgets"
import type { HomeWidgetsResponse } from "@/features/home/types"
import { apiRequest } from "@/lib/api/client"

export function useAddHomeWidgetMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    scope: homeWidgetsMutationScope,
    mutationFn: async (artifactId: string) => {
      const queryKey = homeWidgetQueryKeys.list()
      const response = await apiRequest<HomeWidgetsResponse>("/home/widgets", {
        body: { artifact_id: artifactId },
        method: "POST",
      })
      await storeHomeWidgets(queryClient, queryKey, response)
    },
  })
}
