// apps/web/src/lib/widgets.ts

export const WIDGET_SIZES = ["small", "wide", "large"] as const
export type WidgetSize = (typeof WIDGET_SIZES)[number]

export const WIDGET_SIZE_LABELS = {
  small: "Small",
  wide: "Wide",
  large: "Large",
} satisfies Record<WidgetSize, string>

// What a version of a widget or an HTML Artifact declares. Saved with each version.
export type LiveSettings = {
  // Only a widget has a size.
  size?: WidgetSize
  slots: WidgetSlot[]
  sources: WidgetSource[]
  prompts: WidgetPrompt[]
  // Only an Artifact can change anything. Settings saved before actions were added don't have it.
  actions?: ArtifactAction[]
  // Only an Artifact can ask a model. Settings saved before model calls were added don't have it.
  model_calls?: ArtifactModelCall[]
}

// Saved with each version, so an old version shows at its own size.
export type WidgetSettings = LiveSettings & { size: WidgetSize }

// What reads the data. The words a person sees follow it.
export type LiveKind = "widget" | "artifact"

// A named place for data an agent saves.
export type WidgetSlot = { key: string; description: string }

// One fixed read, described for the person it reads for.
export type WidgetSource = {
  key: string
  label: string
  // Null for a read with no connected account, such as a Knowledge Base search.
  provider_key: string | null
  // Tool results saved before these were added don't have them.
  provider_label?: string | null
  account_id?: string | null
  account_label: string | null
  details: { label: string; value: string }[]
  refresh_minutes: number
  switch_label: string | null
  options: { value: string; label: string }[]
  // What the Artifact fills in on each read. Such a source is read only when the person asks.
  // Settings saved before inputs were added don't have it.
  inputs?: WidgetInput[]
}

export type WidgetInputValue = string | number | boolean

export const WIDGET_INPUT_TYPES = [
  "text",
  "number",
  "whole_number",
  "yes_no",
  "choice",
  "date",
] as const

// One value an Artifact passes with a read. The server works the type out from the tool.
export type WidgetInput = {
  name: string
  label: string
  type: (typeof WIDGET_INPUT_TYPES)[number]
  options: string[]
  example: WidgetInputValue
}

// One fixed change an Artifact can ask for, described for the person who approves it.
export type ArtifactAction = {
  key: string
  label: string
  tool_label: string
  // Null for a tool with no connected account.
  provider_key: string | null
  provider_label: string | null
  account_id: string | null
  account_label: string | null
  details: { label: string; value: string }[]
  inputs: WidgetInput[]
}

// All an Artifact's script learns about a change it asked for.
export type ArtifactActionStatus =
  "done" | "cancelled" | "unavailable" | "limited" | "failed" | "unknown"

// One fixed request an Artifact can make to the workspace's model.
export type ArtifactModelCall = { key: string; label: string; instructions: string }

// All an Artifact's script learns about a request to the model: the answer, or that there is none.
export type ArtifactModelAnswer =
  { status: "done"; text: string } | { status: "unavailable" | "limited" | "failed" }

// The most text an Artifact can send with one request. Matches the API's limit.
export const MODEL_CALL_TEXT_MAX_LENGTH = 20_000

// A fixed message a button types into a new conversation.
export type WidgetPrompt = { key: string; text: string; agent_id: string | null }

export type WidgetData = {
  data: unknown
  saved_at: string | null
  // Why there is no data, or why this is an older answer.
  problem: string | null
  option: string | null
  refresh_minutes: number | null
}

export type WidgetDataRequest = {
  key: string
  option?: string
  // Reads the account again, however recent the saved answer is.
  refresh?: boolean
  // One value for each input of the source. Only an Artifact passes them.
  values?: Record<string, WidgetInputValue>
}

// How the last read of a source went, for the app to show beside the widget's title.
export type WidgetReadStatus = {
  key: string
  // The choice the person made in the widget, when this read answered one.
  chosen: string | null
  // When this page got the answer.
  receivedAt: number
  savedAt: string | null
  problem: string | null
}

// Each new count reads the widget's data again.
export type WidgetRefresh = { count: number; force: boolean }

const WIDGET_PROBLEM_TEXT: Record<string, string> = {
  not_on_home: "Add this widget to Home to see its data.",
  old_version: "A newer version of this widget has replaced this one.",
  tool_off: "The agent that built this widget can't read this data any more.",
  no_access: "You don't have access to the account this widget reads.",
  not_connected: "Reconnect the account this widget reads.",
  daily_limit: "Your widgets have reached their limit for today.",
  invalid_request: "This read doesn't work any more. Ask an agent to fix the widget.",
  too_large: "There is too much data to show. Ask an agent to have the widget read less.",
  rate_limited: "The account is busy. Try again in a few minutes.",
}

const ARTIFACT_PROBLEM_TEXT: Record<string, string> = {
  old_version: "This is an earlier version. Open the current one to see its data.",
  tool_off: "The agent that built this can't read this data any more.",
  no_access: "You don't have access to the account this reads.",
  not_connected: "Reconnect the account this reads.",
  daily_limit: "You've reached today's limit for live data.",
  invalid_request: "This read doesn't work any more. Ask an agent to fix it.",
  too_large: "There is too much data to show. Ask an agent to have it read less.",
  rate_limited: "The account is busy. Try again in a few minutes.",
  lookup_limit: "Wait a minute, then try again.",
}

// Reads that a check stopped. Any other problem may clear by itself.
export const REFUSED_PROBLEMS = new Set([
  "not_on_home",
  "old_version",
  "tool_off",
  "no_access",
  "not_connected",
])

export function widgetProblemText(problem: string, kind: LiveKind = "widget") {
  const text = kind === "artifact" ? ARTIFACT_PROBLEM_TEXT : WIDGET_PROBLEM_TEXT
  return text[problem] ?? "This data didn't load. Try again in a few minutes."
}

const REFRESH_RATE_LABELS = new Map([
  [15, "Every 15 Minutes"],
  [60, "Every Hour"],
  [240, "Every 4 Hours"],
  [1_440, "Once a Day"],
  [10_080, "Once a Week"],
])
export const REFRESH_RATES = [...REFRESH_RATE_LABELS.keys()]

export function refreshRateLabel(minutes: number) {
  const label = REFRESH_RATE_LABELS.get(minutes)
  if (label) {
    return label
  }
  return minutes % 60 === 0
    ? `Every ${String(minutes / 60)} Hours`
    : `Every ${String(minutes)} Minutes`
}

// Fixed boxes, because a widget lays itself out for one of these sizes and never scrolls.
export const WIDGET_FRAME_BOX_CLASS = {
  small: "h-35 w-72",
  wide: "h-35 w-148",
  large: "h-83 w-148",
} satisfies Record<WidgetSize, string>
