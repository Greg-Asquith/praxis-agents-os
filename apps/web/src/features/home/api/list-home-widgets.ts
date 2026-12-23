// apps/web/src/features/home/api/list-home-widgets.ts

import { queryOptions, useQuery, type QueryClient } from "@tanstack/react-query"

import type { HomeWidgetsResponse } from "@/features/home/types"
import { apiRequest } from "@/lib/api/client"
import { createWorkspaceScopedQueryKeys } from "@/lib/workspace"

export const homeWidgetQueryKeys = createWorkspaceScopedQueryKeys("home-widgets")

// Layout changes run one at a time, so an older answer can't replace a newer layout.
export const homeWidgetsMutationScope = { id: "home-widgets" }

function homeWidgetsQueryOptions() {
  return queryOptions({
    queryKey: homeWidgetQueryKeys.list(),
    queryFn: () => apiRequest<HomeWidgetsResponse>("/home/widgets"),
  })
}

export function useHomeWidgetsQuery() {
  return useQuery(homeWidgetsQueryOptions())
}

// Keeps a saved layout, dropping any read that started before the save.
export async function storeHomeWidgets(
  queryClient: QueryClient,
  queryKey: ReturnType<typeof homeWidgetQueryKeys.list>,
  response: HomeWidgetsResponse
) {
  await queryClient.cancelQueries({ queryKey })
  queryClient.setQueryData(queryKey, response)
}
