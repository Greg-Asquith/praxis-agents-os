// apps/web/src/features/home/use-home-widgets.ts

import { usePendingHomeWidgetChanges } from "@/features/home/api/change-home-widgets"
import { useHomeWidgetsQuery } from "@/features/home/api/list-home-widgets"
import { changeWidgetLayout } from "@/features/home/widget-layout"

// The person's Home as they last left it: the saved layout with any unsaved changes on top.
export function useHomeWidgets() {
  const { data, isError, refetch } = useHomeWidgetsQuery()
  const pending = usePendingHomeWidgetChanges()
  return {
    followsDefault: data?.source === "workspace",
    hasDefault: data?.has_workspace_default ?? false,
    isError: isError && data === undefined,
    items: data ? pending.reduce(changeWidgetLayout, data.items) : undefined,
    maxItems: data?.max_items ?? 0,
    refetch,
  }
}
