// apps/web/src/features/home/types.ts

import type { WidgetSize } from "@/lib/widgets"

export type HomeWidget = {
  artifact_id: string
  title: string
  current_version_id: string
  size: WidgetSize
  // The person's own conversation that made the widget, or null when it was someone else's.
  conversation_id: string | null
  can_edit: boolean
}

export type HomeWidgetsResponse = {
  items: HomeWidget[]
  max_items: number
}
