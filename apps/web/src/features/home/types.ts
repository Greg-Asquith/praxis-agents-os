// apps/web/src/features/home/types.ts

import type { WidgetSettings } from "@/lib/widgets"

export type HomeWidget = WidgetSettings & {
  artifact_id: string
  title: string
  current_version_id: string
  // The person's own conversation that made the widget, or null when it was someone else's.
  conversation_id: string | null
  // The person's own rate for every source, or null for the rate each was built with.
  refresh_minutes: number | null
  // The choice the person last made on each source's switch.
  options: Record<string, string>
  can_edit: boolean
}

export type HomeWidgetsResponse = {
  items: HomeWidget[]
  max_items: number
  // "workspace" while the person follows the workspace default, "member" once they change it.
  source: "workspace" | "member"
  has_workspace_default: boolean
}
