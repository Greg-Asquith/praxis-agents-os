// apps/web/src/features/home/types.ts

import type { WidgetSettings } from "@/lib/widgets"

export type HomeWidget = WidgetSettings & {
  artifact_id: string
  title: string
  current_version_id: string
  // The person's own conversation that made the widget, or null when it was someone else's.
  conversation_id: string | null
  can_edit: boolean
}

export type HomeWidgetsResponse = {
  items: HomeWidget[]
  max_items: number
}
