// apps/web/src/features/home/components/home-widget-card.tsx

import { useEffect, useRef, useState } from "react"
import { useQueryClient } from "@tanstack/react-query"

import { SavedWidgetFrame } from "@/features/artifacts/components/saved-widget-frame"
import { homeWidgetQueryKeys } from "@/features/home/api/list-home-widgets"
import { HomeWidgetReadStatus } from "@/features/home/components/home-widget-read-status"
import { HomeWidgetMenu } from "@/features/home/components/home-widget-menu"
import type { HomeWidget } from "@/features/home/types"
import { useWidgetRefresh } from "@/features/home/use-widget-refresh"
import type { WidgetLayoutChange } from "@/features/home/widget-layout"
import { cn } from "@/lib/utils"
import type { WidgetSize } from "@/lib/widgets"

const WIDGET_SPAN_CLASS = {
  small: "",
  wide: "sm:col-span-2",
  large: "row-span-2 sm:col-span-2",
} satisfies Record<WidgetSize, string>

export function HomeWidgetCard({
  draggingId,
  index,
  isLast,
  onChange,
  onDragChange,
  widget,
}: {
  draggingId: string | null
  index: number
  isLast: boolean
  onChange: (change: WidgetLayoutChange) => void
  onDragChange: (artifactId: string | null) => void
  widget: HomeWidget
}) {
  const cardRef = useRef<HTMLLIElement>(null)
  const [isNear, setIsNear] = useState(false)
  const [isDropTarget, setIsDropTarget] = useState(false)
  const queryClient = useQueryClient()
  const { reads, refresh, refreshNow, takeRead } = useWidgetRefresh(widget)
  const artifactId = widget.artifact_id
  const canDropHere = draggingId !== null && draggingId !== artifactId

  // A widget loads once it is within a screen of view.
  useEffect(() => {
    const card = cardRef.current
    if (!card || isNear) {
      return
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setIsNear(true)
        }
      },
      // The app scrolls inside main, and a margin applies only to the root that scrolls.
      { root: card.closest("main"), rootMargin: "100% 0px" }
    )
    observer.observe(card)
    return () => {
      observer.disconnect()
    }
  }, [isNear])

  return (
    // The app draws the title and border, so a widget can't pass itself off as part of the app.
    <li
      className={cn(
        "bg-card flex min-w-0 flex-col overflow-hidden rounded-lg border",
        WIDGET_SPAN_CLASS[widget.size],
        draggingId === artifactId && "opacity-50",
        isDropTarget && canDropHere && "ring-ring ring-2"
      )}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
          setIsDropTarget(false)
        }
      }}
      onDragOver={(event) => {
        if (canDropHere) {
          event.preventDefault()
          setIsDropTarget(true)
        }
      }}
      onDrop={(event) => {
        setIsDropTarget(false)
        if (canDropHere) {
          event.preventDefault()
          onChange({ type: "place", artifactId: draggingId, index })
          onDragChange(null)
        }
      }}
      ref={cardRef}
      style={{ order: index }}
    >
      <header
        className="flex h-9 shrink-0 cursor-grab items-center gap-2 border-b pr-1.5 pl-3 active:cursor-grabbing"
        draggable
        onDragEnd={() => {
          onDragChange(null)
        }}
        onDragStart={(event) => {
          event.dataTransfer.effectAllowed = "move"
          // Firefox starts a drag only when it carries data.
          event.dataTransfer.setData("text/plain", widget.title)
          onDragChange(artifactId)
        }}
      >
        <h3 className="min-w-0 flex-1 truncate text-xs font-medium" title={widget.title}>
          {widget.title}
        </h3>
        <HomeWidgetReadStatus reads={reads} />
        <HomeWidgetMenu
          index={index}
          isLast={isLast}
          onChange={onChange}
          onRefresh={refreshNow}
          widget={widget}
        />
      </header>
      {/* A frame takes the drag events over it, so none may while a widget is on the move. */}
      <div
        className={cn("flex min-h-0 flex-1 flex-col", draggingId !== null && "pointer-events-none")}
      >
        {isNear ? (
          <SavedWidgetFrame
            artifactId={artifactId}
            fill
            onRead={(read) => {
              takeRead(read)
              if (read.problem === "old_version") {
                void queryClient.invalidateQueries({ queryKey: homeWidgetQueryKeys.list() })
              }
              // A refresh repeats the choice already saved, which is no change to the layout.
              if (read.chosen !== null && read.chosen !== widget.options[read.key]) {
                onChange({ type: "choose", artifactId, key: read.key, option: read.chosen })
              }
            }}
            refresh={refresh}
            settings={widget}
            title={widget.title}
            versionId={widget.current_version_id}
          />
        ) : null}
      </div>
    </li>
  )
}
