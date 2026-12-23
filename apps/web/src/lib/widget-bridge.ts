// apps/web/src/lib/widget-bridge.ts

import type { AppFont } from "@/lib/app-fonts"
import { isRecord } from "@/lib/guards"
import type { WidgetSize } from "@/lib/widgets"

// The two window messages. Everything else goes over the port. The names match the API's
// widget kit, which stored widgets run under, so changing one changes both.
const WIDGET_READY_TYPE = "app-frame-ready"
export const WIDGET_INIT_TYPE = "app-frame-init"

type WidgetContext = {
  theme: "light" | "dark"
  size: WidgetSize
  locale: string
  timeZone: string
  tokens: Record<string, string>
}

export type WidgetAppMessage =
  | ({ type: "init" | "context" } & WidgetContext)
  | ({ type: "font"; data: ArrayBuffer } & Omit<AppFont, "url">)

type WidgetPortMessage = { type: "open_link"; href: string }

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
export function isWidgetReady(event: MessageEvent, frame: Window | null) {
  return (
    frame !== null &&
    event.source === frame &&
    isRecord(event.data) &&
    event.data["type"] === WIDGET_READY_TYPE
  )
}

// A message the app accepts from a widget's port, or null for anything else.
export function readWidgetPortMessage(data: unknown): WidgetPortMessage | null {
  if (isRecord(data) && data["type"] === "open_link" && typeof data["href"] === "string") {
    return { type: "open_link", href: data["href"] }
  }
  return null
}

// How the app looks now, for a frame that can't read the app's styles.
export function readWidgetContext(size: WidgetSize): WidgetContext {
  const root = document.documentElement
  const styles = getComputedStyle(root)
  return {
    theme: root.classList.contains("dark") ? "dark" : "light",
    size,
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
