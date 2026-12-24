// apps/web/src/lib/widgets.ts

export const WIDGET_SIZES = ["small", "wide", "large"] as const
export type WidgetSize = (typeof WIDGET_SIZES)[number]

export const WIDGET_SIZE_LABELS = {
  small: "Small",
  wide: "Wide",
  large: "Large",
} satisfies Record<WidgetSize, string>

// Saved with each version, so an old version shows at its own size.
export type WidgetSettings = { size: WidgetSize; slots: WidgetSlot[]; prompts: WidgetPrompt[] }

// A named place for data an agent saves.
export type WidgetSlot = { key: string; description: string }

// A fixed message a button types into a new conversation.
export type WidgetPrompt = { key: string; text: string; agent_id: string | null }

export type WidgetData = { data: unknown; saved_at: string | null }

// Fixed boxes, because a widget lays itself out for one of these sizes and never scrolls.
export const WIDGET_FRAME_BOX_CLASS = {
  small: "h-35 w-72",
  wide: "h-35 w-148",
  large: "h-83 w-148",
} satisfies Record<WidgetSize, string>
