// apps/web/src/features/home/use-widget-refresh.ts

import { useEffect, useRef, useState } from "react"

import type { HomeWidget } from "@/features/home/types"
import type { WidgetReadStatus, WidgetRefresh } from "@/lib/widgets"

const MINUTE_MS = 60_000
// How long to wait before trying a read again after one that failed.
const RETRY_MS = 15 * MINUTE_MS

// When a source should next be read. Never at once, so a clock that runs fast can't cause a loop.
export function nextReadAt(
  { problem, receivedAt, savedAt }: WidgetReadStatus,
  refreshMinutes: number
) {
  const earliest = receivedAt + (problem ? RETRY_MS : MINUTE_MS)
  return savedAt ? Math.max(Date.parse(savedAt) + refreshMinutes * MINUTE_MS, earliest) : earliest
}

// Keeps a widget's sources as recent as the person asked for while Home is open and in view.
export function useWidgetRefresh(widget: HomeWidget) {
  const [refresh, setRefresh] = useState<WidgetRefresh>({ count: 0, force: false })
  const [reads, setReads] = useState<Record<string, WidgetReadStatus>>({})
  const declared = widget.sources.flatMap((source) => {
    const read = reads[source.key]
    return read ? [{ read, minutes: widget.refresh_minutes ?? source.refresh_minutes }] : []
  })
  const dueAt = Math.min(...declared.map(({ minutes, read }) => nextReadAt(read, minutes)))
  // The due time moves only when an answer arrives, so each one starts a single refresh.
  const refreshedForRef = useRef<number | null>(null)

  useEffect(() => {
    if (!Number.isFinite(dueAt)) {
      return
    }
    function readIfDue() {
      if (!document.hidden && Date.now() >= dueAt && refreshedForRef.current !== dueAt) {
        refreshedForRef.current = dueAt
        setRefresh(({ count }) => ({ count: count + 1, force: false }))
      }
    }
    const timer = setTimeout(readIfDue, Math.max(dueAt - Date.now(), 0))
    document.addEventListener("visibilitychange", readIfDue)
    return () => {
      clearTimeout(timer)
      document.removeEventListener("visibilitychange", readIfDue)
    }
  }, [dueAt])

  return {
    reads: declared.map(({ read }) => read),
    refresh,
    refreshNow: () => {
      setRefresh(({ count }) => ({ count: count + 1, force: true }))
    },
    takeRead: (read: WidgetReadStatus) => {
      // A request that never reached the API says nothing about the figures still on show.
      setReads((current) => ({
        ...current,
        [read.key]: {
          ...read,
          savedAt:
            read.savedAt ??
            (read.problem === "failed" ? (current[read.key]?.savedAt ?? null) : null),
        },
      }))
    },
  }
}
