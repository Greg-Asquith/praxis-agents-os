// apps/web/src/components/html/use-widget-data.ts

import { useRef } from "react"

import type { WidgetDataAnswer } from "@/lib/widget-bridge"
import type { WidgetData, WidgetSlot } from "@/lib/widgets"

// A widget that asks again and again gets the same answer for this long.
const ANSWER_LIFETIME_MS = 5_000

export type ReadWidgetData = (key: string) => Promise<WidgetData>

// Answers a widget's requests for the data saved under the keys its version declares.
export function useWidgetData({
  readData,
  slots,
}: {
  readData: ReadWidgetData
  slots: WidgetSlot[]
}) {
  const answersRef = useRef(
    new Map<string, { askedAt: number; answer: Promise<WidgetDataAnswer> }>()
  )

  return function getData(key: string): Promise<WidgetDataAnswer> {
    if (!slots.some((slot) => slot.key === key)) {
      return Promise.resolve({ status: "error" })
    }
    const now = performance.now()
    const last = answersRef.current.get(key)
    if (last && now - last.askedAt < ANSWER_LIFETIME_MS) {
      return last.answer
    }
    const answer = readData(key).then(
      ({ data, saved_at }): WidgetDataAnswer => ({ status: "ok", data, saved_at }),
      (): WidgetDataAnswer => ({ status: "error" })
    )
    answersRef.current.set(key, { askedAt: now, answer })
    return answer
  }
}
