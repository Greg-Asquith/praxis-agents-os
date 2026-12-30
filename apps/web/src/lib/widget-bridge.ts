// apps/web/src/lib/widget-bridge.ts

import type { AppFont } from "@/lib/app-fonts"
import { isRecord } from "@/lib/guards"
import {
  MODEL_CALL_TEXT_MAX_LENGTH,
  type ArtifactActionStatus,
  type ArtifactModelAnswer,
  type WidgetInput,
  type WidgetInputValue,
  type WidgetSize,
  type WidgetSource,
} from "@/lib/widgets"

// The two window messages. Everything else goes over the port. The names match the API's
// widget kit, which stored widgets run under, so changing one changes both.
const WIDGET_READY_TYPE = "app-frame-ready"
export const WIDGET_INIT_TYPE = "app-frame-init"

type WidgetContext = {
  theme: "light" | "dark"
  // Left out for an HTML Artifact, which has no size.
  size?: WidgetSize
  locale: string
  timeZone: string
  tokens: Record<string, string>
}

// The inputs of each source or action, by key, so the kit can draw a field for each.
export type WidgetInputs = Record<string, WidgetInput[]>

export type WidgetAppMessage =
  | ({ type: "init"; inputs: WidgetInputs; actions: WidgetInputs } & WidgetContext)
  | ({ type: "context" } & WidgetContext)
  | ({ type: "font"; data: ArrayBuffer } & Omit<AppFont, "url">)
  | ({ type: "data.result"; id: string } & WidgetDataAnswer)
  | { type: "action.result"; id: string; status: ArtifactActionStatus }
  | ({ type: "model.result"; id: string } & ArtifactModelAnswer)

// option repeats the choice that was asked for, so the widget can drop an answer it no longer needs.
export type WidgetDataAnswer = { option?: string } & (
  | { status: "ok"; data: unknown; saved_at: string | null; choice?: WidgetChoice }
  // refused clears what the widget already shows, because the person can't read it any more.
  | { status: "error"; message?: string; refused?: boolean }
)

type WidgetChoice = { label: string | null; options: WidgetSource["options"]; value: string }

type WidgetPortMessage =
  | { type: "open_link"; href: string }
  | { type: "prompt.open"; key: string }
  | {
      type: "data.get"
      id: string
      key: string
      option?: string
      values?: Record<string, WidgetInputValue>
    }
  | { type: "action.run"; id: string; key: string; values: Record<string, WidgetInputValue> }
  | { type: "model.run"; id: string; key: string; text: string }
  // Holds the ID of a message the app can't read, so the widget can be told instead of waiting.
  | { type: "unreadable"; id: string; request: "data" | "action" | "model" }

// Every variable in the :root block of index.css. A test keeps the two the same.
export const TOKEN_NAMES = [
  "--background",
  "--foreground",
  "--card",
  "--card-foreground",
  "--popover",
  "--popover-foreground",
  "--primary",
  "--primary-hover",
  "--primary-foreground",
  "--link",
  "--media",
  "--media-foreground",
  "--media-overlay",
  "--secondary",
  "--secondary-foreground",
  "--muted",
  "--muted-foreground",
  "--accent",
  "--accent-foreground",
  "--destructive",
  "--success",
  "--success-foreground",
  "--warning",
  "--warning-foreground",
  "--warning-text",
  "--border",
  "--input",
  "--ring",
  "--chart-1",
  "--chart-2",
  "--chart-3",
  "--chart-4",
  "--chart-5",
  "--agent-1",
  "--agent-2",
  "--agent-3",
  "--agent-4",
  "--agent-5",
  "--agent-6",
  "--agent-7",
  "--agent-8",
  "--radius",
  "--sidebar",
  "--sidebar-foreground",
  "--sidebar-primary",
  "--sidebar-primary-foreground",
  "--sidebar-accent",
  "--sidebar-accent-foreground",
  "--sidebar-border",
  "--sidebar-ring",
]

// True only for the ready message from this frame's own window.
export function isWidgetReady(event: MessageEvent, frame: Window) {
  return event.source === frame && isRecord(event.data) && event.data["type"] === WIDGET_READY_TYPE
}

// A message the app accepts from a widget's port, or null for anything else.
export function readWidgetPortMessage(data: unknown): WidgetPortMessage | null {
  if (!isRecord(data)) {
    return null
  }
  const { href, id, key, option, text, type, values } = data
  if (type === "open_link" && typeof href === "string") {
    return { type, href }
  }
  if (type === "prompt.open" && typeof key === "string") {
    return { type, key }
  }
  if (typeof id !== "string") {
    return null
  }
  if (type === "model.run") {
    const fits =
      typeof text === "string" && text.length > 0 && text.length <= MODEL_CALL_TEXT_MAX_LENGTH
    return typeof key === "string" && fits
      ? { type, id, key, text }
      : { type: "unreadable", id, request: "model" }
  }
  const inputs = values === undefined ? undefined : readInputValues(values)
  if (type === "action.run") {
    return typeof key === "string" && inputs !== null
      ? { type, id, key, values: inputs ?? {} }
      : { type: "unreadable", id, request: "action" }
  }
  return type === "data.get" && typeof key === "string" && inputs !== null
    ? {
        type,
        id,
        key,
        ...(typeof option === "string" ? { option } : {}),
        ...(inputs ? { values: inputs } : {}),
      }
    : { type: "unreadable", id, request: "data" }
}

function readInputValues(values: unknown) {
  if (!isRecord(values)) {
    return null
  }
  const inputs: Record<string, WidgetInputValue> = {}
  for (const [name, value] of Object.entries(values)) {
    if (typeof value !== "string" && typeof value !== "number" && typeof value !== "boolean") {
      return null
    }
    inputs[name] = value
  }
  return inputs
}

// How the app looks now, for a frame that can't read the app's styles.
export function readWidgetContext(size: WidgetSize | undefined): WidgetContext {
  const root = document.documentElement
  const styles = getComputedStyle(root)
  return {
    theme: root.classList.contains("dark") ? "dark" : "light",
    ...(size ? { size } : {}),
    locale: navigator.language,
    timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    tokens: {
      ...Object.fromEntries(
        TOKEN_NAMES.map((name) => [name, styles.getPropertyValue(name).trim()] as const)
      ),
      // Tailwind keeps this one out of :root, so it comes from the font the page uses.
      "--font-sans": styles.fontFamily,
    },
  }
}
