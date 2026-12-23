// apps/web/src/lib/widgets.ts

export type WidgetSize = "small" | "wide" | "large"

// Saved with each version, so an old version shows at its own size.
export type WidgetSettings = { size: WidgetSize }

// Fixed boxes, because a widget lays itself out for one of these sizes and never scrolls.
export const WIDGET_FRAME_BOX_CLASS = {
  small: "h-35 w-72",
  wide: "h-35 w-148",
  large: "h-83 w-148",
} satisfies Record<WidgetSize, string>
