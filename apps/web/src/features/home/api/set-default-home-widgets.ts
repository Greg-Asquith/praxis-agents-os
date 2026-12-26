// apps/web/src/features/home/api/set-default-home-widgets.ts

import { useMutation, useQueryClient } from "@tanstack/react-query"

import {
  homeWidgetQueryKeys,
  homeWidgetsMutationScope,
  storeHomeWidgets,
} from "@/features/home/api/list-home-widgets"
import type { HomeWidgetsResponse } from "@/features/home/types"
import { apiRequest } from "@/lib/api/client"

// Saves this person's layout as the workspace default. The API reads the saved layout, so the
// shared scope makes this wait for any change still being saved.
export function useSetDefaultHomeWidgetsMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    scope: homeWidgetsMutationScope,
    mutationFn: async () => {
      const queryKey = homeWidgetQueryKeys.list()
      const response = await apiRequest<HomeWidgetsResponse>("/home/widgets/default", {
        method: "PUT",
      })
      await storeHomeWidgets(queryClient, queryKey, response)
    },
  })
}
