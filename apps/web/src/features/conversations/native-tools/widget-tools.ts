// apps/web/src/features/conversations/native-tools/widget-tools.ts

import { isOneOf, isRecord } from "@/lib/guards"
import {
  WIDGET_INPUT_TYPES,
  WIDGET_SIZES,
  type LiveSettings,
  type WidgetInput,
  type WidgetPrompt,
  type WidgetSize,
  type WidgetSlot,
  type WidgetSource,
} from "@/lib/widgets"

export const CREATE_WIDGET_TOOL_NAME = "create_widget"
export const UPDATE_WIDGET_TOOL_NAME = "update_widget"
export const SET_WIDGET_DATA_TOOL_NAME = "set_widget_data"

const SIZES: ReadonlySet<WidgetSize> = new Set(WIDGET_SIZES)
const INPUT_TYPES: ReadonlySet<WidgetInput["type"]> = new Set(WIDGET_INPUT_TYPES)

export type WidgetToolResult = Omit<LiveSettings, "size"> & {
  // Null when the tool saved data to a slot of an HTML Artifact, which has no size.
  size: WidgetSize | null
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
    (value["size"] !== null && !isOneOf(SIZES, value["size"]))
  ) {
    return null
  }
  return {
    artifact_id: value["artifact_id"],
    version_id: value["version_id"],
    title: value["title"],
    size: value["size"],
    slots: Array.isArray(value["slots"]) ? value["slots"].filter(isSlot) : [],
    sources: Array.isArray(value["sources"]) ? value["sources"].filter(isSource) : [],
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

function isSource(value: unknown): value is WidgetSource {
  return (
    isRecord(value) &&
    typeof value["key"] === "string" &&
    typeof value["label"] === "string" &&
    isTextOrNull(value["provider_key"]) &&
    isTextOrNull(value["account_label"]) &&
    (value["provider_label"] === undefined || isTextOrNull(value["provider_label"])) &&
    (value["account_id"] === undefined || isTextOrNull(value["account_id"])) &&
    typeof value["refresh_minutes"] === "number" &&
    (value["switch_label"] === null || typeof value["switch_label"] === "string") &&
    isLabelledList(value["details"]) &&
    isLabelledList(value["options"]) &&
    (value["inputs"] === undefined ||
      (Array.isArray(value["inputs"]) && value["inputs"].every(isInput)))
  )
}

function isInput(value: unknown): value is WidgetInput {
  return (
    isRecord(value) &&
    typeof value["name"] === "string" &&
    typeof value["label"] === "string" &&
    isOneOf(INPUT_TYPES, value["type"]) &&
    Array.isArray(value["options"]) &&
    value["options"].every((option) => typeof option === "string") &&
    ["string", "number", "boolean"].includes(typeof value["example"])
  )
}

function isTextOrNull(value: unknown) {
  return value === null || typeof value === "string"
}

function isLabelledList(value: unknown) {
  return (
    Array.isArray(value) &&
    value.every(
      (item) =>
        isRecord(item) && typeof item["label"] === "string" && typeof item["value"] === "string"
    )
  )
}
