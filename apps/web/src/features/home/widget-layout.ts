// apps/web/src/features/home/widget-layout.ts

import type { HomeWidget } from "@/features/home/types"
import type { WidgetSize } from "@/lib/widgets"

// Each change names its result, so applying one to a layout that already has it does nothing.
export type WidgetLayoutChange =
  | { type: "place"; artifactId: string; index: number }
  | { type: "resize"; artifactId: string; size: WidgetSize }
  | { type: "set_rate"; artifactId: string; minutes: number | null }
  | { type: "choose"; artifactId: string; key: string; option: string }
  | { type: "remove"; artifactId: string }

// The next layout, or the same array when the change does nothing.
export function changeWidgetLayout(items: HomeWidget[], change: WidgetLayoutChange): HomeWidget[] {
  const index = items.findIndex((item) => item.artifact_id === change.artifactId)
  const current = items[index]
  if (!current) {
    return items
  }
  const others = items.filter((item) => item !== current)
  if (change.type === "remove") {
    return others
  }
  if (change.type === "resize") {
    return current.size === change.size
      ? items
      : items.with(index, { ...current, size: change.size })
  }
  if (change.type === "set_rate") {
    return current.refresh_minutes === change.minutes
      ? items
      : items.with(index, { ...current, refresh_minutes: change.minutes })
  }
  if (change.type === "choose") {
    return current.options[change.key] === change.option
      ? items
      : items.with(index, {
          ...current,
          options: { ...current.options, [change.key]: change.option },
        })
  }
  const target = Math.min(Math.max(change.index, 0), others.length)
  return target === index ? items : others.toSpliced(target, 0, current)
}

// The order to keep widgets in the page. A frame that moves in the document reloads, so the ones
// already there stay put and the grid shows the person's order with CSS.
export function keepDocumentOrder(previous: string[], ids: string[]): string[] {
  const kept = previous.filter((id) => ids.includes(id))
  const added = ids.filter((id) => !previous.includes(id))
  return added.length === 0 && kept.length === previous.length ? previous : [...kept, ...added]
}
