// apps/web/src/features/conversations/native-tools/widget-tools.ts

import { isOneOf, isRecord } from "@/lib/guards"
import { WIDGET_SIZES, type WidgetSize } from "@/lib/widgets"

export const CREATE_WIDGET_TOOL_NAME = "create_widget"
export const UPDATE_WIDGET_TOOL_NAME = "update_widget"

const SIZES: ReadonlySet<WidgetSize> = new Set(WIDGET_SIZES)

export type WidgetToolResult = {
  artifact_id: string
  version_id: string
  title: string
  size: WidgetSize
}

export function widgetToolResult(value: unknown): WidgetToolResult | null {
  if (
    !isRecord(value) ||
    typeof value["artifact_id"] !== "string" ||
    typeof value["version_id"] !== "string" ||
    typeof value["title"] !== "string" ||
    !isOneOf(SIZES, value["size"])
  ) {
    return null
  }
  return {
    artifact_id: value["artifact_id"],
    version_id: value["version_id"],
    title: value["title"],
    size: value["size"],
  }
}
