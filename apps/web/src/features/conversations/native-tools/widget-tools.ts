// apps/web/src/features/conversations/native-tools/widget-tools.ts

import { isOneOf, isRecord } from "@/lib/guards"
import {
  WIDGET_SIZES,
  type WidgetPrompt,
  type WidgetSettings,
  type WidgetSize,
  type WidgetSlot,
} from "@/lib/widgets"

export const CREATE_WIDGET_TOOL_NAME = "create_widget"
export const UPDATE_WIDGET_TOOL_NAME = "update_widget"
export const SET_WIDGET_DATA_TOOL_NAME = "set_widget_data"

const SIZES: ReadonlySet<WidgetSize> = new Set(WIDGET_SIZES)

export type WidgetToolResult = WidgetSettings & {
  artifact_id: string
  version_id: string
  title: string
  // The slot written, when the tool saved data rather than a version.
  key: string | null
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
    slots: Array.isArray(value["slots"]) ? value["slots"].filter(isSlot) : [],
    prompts: Array.isArray(value["prompts"]) ? value["prompts"].filter(isPrompt) : [],
    key: typeof value["key"] === "string" ? value["key"] : null,
  }
}

function isSlot(value: unknown): value is WidgetSlot {
  return (
    isRecord(value) && typeof value["key"] === "string" && typeof value["description"] === "string"
  )
}

function isPrompt(value: unknown): value is WidgetPrompt {
  return (
    isRecord(value) &&
    typeof value["key"] === "string" &&
    typeof value["text"] === "string" &&
    (value["agent_id"] === null || typeof value["agent_id"] === "string")
  )
}
