// apps/web/src/components/html/use-widget-data.ts

import { useRef } from "react"

import type { WidgetDataAnswer } from "@/lib/widget-bridge"
import {
  REFUSED_PROBLEMS,
  widgetProblemText,
  type WidgetData,
  type WidgetDataRequest,
  type LiveKind,
  type LiveSettings,
  type WidgetReadStatus,
  type WidgetSource,
} from "@/lib/widgets"

// A widget that asks again and again gets the same answer for this long.
const ANSWER_LIFETIME_MS = 5_000
// Lookups one open Artifact can have under way. The server has its own limit for each person.
const MAX_LOOKUPS_AT_ONCE = 3

export type ReadWidgetData = (request: WidgetDataRequest) => Promise<WidgetData>

// A slot has no status, because nothing outside is read for it.
type SourceAnswer = { answer: WidgetDataAnswer; status?: WidgetReadStatus }

// Answers a frame's requests for the slots and sources its version declares.
export function useWidgetData({
  canLookUp,
  kind,
  onRead,
  readData,
  refreshCount,
  settings,
}: {
  // True while the person has just acted inside the frame.
  canLookUp: () => boolean
  kind: LiveKind
  onRead: ((status: WidgetReadStatus) => void) | undefined
  readData: ReadWidgetData
  refreshCount: number
  settings: LiveSettings
}) {
  const answersRef = useRef(new Map<string, { askedAt: number; answer: Promise<SourceAnswer> }>())
  const answeredCountRef = useRef(refreshCount)
  const lookupsRef = useRef(0)

  async function readSource(
    source: WidgetSource,
    request: WidgetDataRequest
  ): Promise<SourceAnswer> {
    const option = request.option === undefined ? {} : { option: request.option }
    // Without Trusted Types, the block that stops the frame sending data out is weaker.
    if (!("trustedTypes" in window)) {
      const message =
        kind === "artifact"
          ? "Update your browser to see this data."
          : "Update your browser to see this widget's data."
      return { answer: { ...option, status: "error", message } }
    }
    const result = await readData(request).catch((): WidgetData => ({
      data: null,
      saved_at: null,
      problem: "failed",
      option: null,
      refresh_minutes: null,
    }))
    const status = {
      key: source.key,
      chosen: result.data === null ? null : (request.option ?? null),
      receivedAt: Date.now(),
      savedAt: result.saved_at,
      problem: result.problem,
    }
    if (result.data === null && result.problem) {
      return {
        answer: {
          ...option,
          status: "error",
          message: widgetProblemText(result.problem, kind),
          refused: REFUSED_PROBLEMS.has(result.problem),
        },
        status,
      }
    }
    const choice =
      result.option === null
        ? {}
        : {
            choice: { label: source.switch_label, options: source.options, value: result.option },
          }
    return {
      answer: { ...option, status: "ok", data: result.data, saved_at: result.saved_at, ...choice },
      status,
    }
  }

  // Reads on every call, and only for the person's own action. The server checks each value.
  async function lookUp(
    source: WidgetSource | undefined,
    { key, values = {} }: WidgetDataRequest
  ): Promise<WidgetDataAnswer> {
    const inputs = source?.inputs ?? []
    if (
      !source ||
      inputs.length === 0 ||
      Object.keys(values).length !== inputs.length ||
      !inputs.every((input) => input.name in values) ||
      !canLookUp()
    ) {
      return { status: "error" }
    }
    if (lookupsRef.current >= MAX_LOOKUPS_AT_ONCE) {
      return { status: "error", message: "Wait for the last one to finish, then try again." }
    }
    lookupsRef.current += 1
    try {
      return (await readSource(source, { key, values })).answer
    } finally {
      lookupsRef.current -= 1
    }
  }

  return async function getData(request: WidgetDataRequest): Promise<WidgetDataAnswer> {
    const { key, option } = request
    const source = settings.sources.find((item) => item.key === key)
    if (request.values || source?.inputs?.length) {
      return lookUp(source, request)
    }
    if (!source && !settings.slots.some((slot) => slot.key === key)) {
      return { status: "error" }
    }
    if (option !== undefined && !source?.options.some((item) => item.value === option)) {
      return { status: "error", option }
    }
    const now = performance.now()
    // A refresh reads again, once for each key however often the widget draws it.
    if (answeredCountRef.current !== refreshCount) {
      answeredCountRef.current = refreshCount
      answersRef.current.clear()
    }
    const answerKey = JSON.stringify([key, option])
    let last = answersRef.current.get(answerKey)
    if (!last || now - last.askedAt >= ANSWER_LIFETIME_MS) {
      const answer = source
        ? readSource(source, request)
        : readData({ key }).then(
            ({ data, saved_at }): SourceAnswer => ({ answer: { status: "ok", data, saved_at } }),
            (): SourceAnswer => ({ answer: { status: "error" } })
          )
      last = { askedAt: now, answer }
      answersRef.current.set(answerKey, last)
    }
    const { answer, status } = await last.answer
    // Reported for a repeated answer too, so a person who switches back has that choice kept.
    if (status) {
      onRead?.(status)
    }
    return answer
  }
}
