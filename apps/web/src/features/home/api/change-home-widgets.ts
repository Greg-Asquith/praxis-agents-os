// apps/web/src/features/home/api/change-home-widgets.ts

import { useMutation, useMutationState, useQueryClient } from "@tanstack/react-query"

import {
  homeWidgetQueryKeys,
  homeWidgetsMutationScope,
  storeHomeWidgets,
} from "@/features/home/api/list-home-widgets"
import type { HomeWidgetsResponse } from "@/features/home/types"
import { changeWidgetLayout, type WidgetLayoutChange } from "@/features/home/widget-layout"
import { apiRequest } from "@/lib/api/client"

const changeMutationKey = () => [...homeWidgetQueryKeys.workspace(), "change"] as const

// Saves one change to the layout. The API takes the whole list, so each change is applied to the
// last saved layout when its turn comes, which keeps whatever was added or changed before it.
export function useChangeHomeWidgetsMutation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationKey: changeMutationKey(),
    scope: homeWidgetsMutationScope,
    mutationFn: async (change: WidgetLayoutChange) => {
      const queryKey = homeWidgetQueryKeys.list()
      const saved = queryClient.getQueryData<HomeWidgetsResponse>(queryKey)
      // Using a switch isn't arranging Home, so it doesn't take a person off the default.
      if (change.type === "choose" && saved?.source === "workspace") {
        return
      }
      const items = saved ? changeWidgetLayout(saved.items, change) : undefined
      if (!items || items === saved?.items) {
        return
      }
      const response = await apiRequest<HomeWidgetsResponse>("/home/widgets", {
        body: {
          items: items.map(({ artifact_id, options, refresh_minutes, size }) => ({
            artifact_id,
            options,
            refresh_minutes,
            size,
          })),
        },
        method: "PUT",
      })
      await storeHomeWidgets(queryClient, queryKey, response)
    },
    // A refused save means the layout here is out of date, so the next change needs a fresh one.
    onError: () => queryClient.invalidateQueries({ queryKey: homeWidgetQueryKeys.list() }),
  })
}

// Changes still being saved, oldest first, to show before the API answers.
export function usePendingHomeWidgetChanges() {
  return useMutationState({
    filters: { mutationKey: changeMutationKey(), status: "pending" },
    select: (mutation) => mutation.state.variables as WidgetLayoutChange,
  })
}
