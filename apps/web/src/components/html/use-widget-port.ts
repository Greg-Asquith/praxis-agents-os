// apps/web/src/components/html/use-widget-port.ts

import { useEffect, useEffectEvent, useLayoutEffect, useRef, type RefObject } from "react"

import { findAppFonts, readFontFile } from "@/lib/app-fonts"
import {
  WIDGET_INIT_TYPE,
  isWidgetReady,
  readWidgetContext,
  readWidgetPortMessage,
  type WidgetAppMessage,
  type WidgetDataAnswer,
  type WidgetInputs,
} from "@/lib/widget-bridge"
import type {
  ArtifactActionStatus,
  ArtifactModelAnswer,
  WidgetDataRequest,
  WidgetInputValue,
  WidgetRefresh,
  WidgetSize,
} from "@/lib/widgets"

// A widget asks once for each key it draws, so more than this is a script gone wrong.
const MAX_REQUESTS = 50

// Hands one message port to the widget in a frame, and keeps it told of the theme and size.
export function useWidgetPort({
  actions,
  frameRef,
  getData,
  inputs,
  onOpenLink,
  onOpenPrompt,
  refresh,
  runAction,
  runModel,
  size,
}: {
  actions: WidgetInputs
  frameRef: RefObject<HTMLIFrameElement | null>
  getData: (request: WidgetDataRequest) => Promise<WidgetDataAnswer>
  inputs: WidgetInputs
  onOpenLink: (href: string) => void
  onOpenPrompt: (key: string) => void
  refresh: WidgetRefresh
  runAction: (
    key: string,
    values: Record<string, WidgetInputValue>
  ) => Promise<ArtifactActionStatus>
  runModel: (key: string, text: string) => Promise<ArtifactModelAnswer>
  size: WidgetSize | undefined
}) {
  const portRef = useRef<MessagePort | null>(null)
  // What the widget has asked for, by its ID for each request, so a refresh can answer it again.
  const requestsRef = useRef(new Map<string, WidgetDataRequest>())
  const send = useEffectEvent((type: "init" | "context") => {
    const context = readWidgetContext(size)
    portRef.current?.postMessage(
      (type === "init"
        ? { type, inputs, actions, ...context }
        : { type, ...context }) satisfies WidgetAppMessage
    )
  })
  const sentFontsRef = useRef(new Set<string>())
  // The frame can't load a file, so the app passes over the ones it uses. A widget draws in the
  // system font until they arrive.
  const sendFonts = useEffectEvent(() => {
    const port = portRef.current
    if (!port) {
      return
    }
    for (const { url, ...font } of findAppFonts()) {
      if (sentFontsRef.current.has(url)) {
        continue
      }
      sentFontsRef.current.add(url)
      void readFontFile(url).then((data) => {
        if (data) {
          port.postMessage({ type: "font", data, ...font } satisfies WidgetAppMessage)
        }
      })
    }
  })
  const answerRequest = useEffectEvent(async (id: string, request: WidgetDataRequest) => {
    const result = await getData(request)
    const requests = requestsRef.current
    const { key, option } = request
    // A lookup is read only when the person asks, so a refresh never repeats it.
    // A choice that failed isn't on show, so a refresh keeps asking for the one that is.
    if (request.values) {
      requests.delete(id)
    } else if (!requests.has(id) ? requests.size < MAX_REQUESTS : result.status === "ok") {
      requests.set(id, { key, ...(option === undefined ? {} : { option }) })
    }
    portRef.current?.postMessage({
      type: "data.result",
      id,
      ...result,
    } satisfies WidgetAppMessage)
  })
  // Every request gets one answer, so the script never waits for good.
  const answerAction = useEffectEvent(
    async (id: string, key: string, values: Record<string, WidgetInputValue>) => {
      const status = await runAction(key, values).catch((): ArtifactActionStatus => "unknown")
      portRef.current?.postMessage({
        type: "action.result",
        id,
        status,
      } satisfies WidgetAppMessage)
    }
  )
  const answerModel = useEffectEvent(async (id: string, key: string, text: string) => {
    const answer = await runModel(key, text).catch((): ArtifactModelAnswer => ({
      status: "failed",
    }))
    portRef.current?.postMessage({ type: "model.result", id, ...answer } satisfies WidgetAppMessage)
  })
  const readAgain = useEffectEvent(() => {
    for (const [id, request] of requestsRef.current) {
      void answerRequest(id, { ...request, refresh: refresh.force })
    }
  })
  const receive = useEffectEvent((data: unknown) => {
    const message = readWidgetPortMessage(data)
    switch (message?.type) {
      case "open_link":
        onOpenLink(message.href)
        break
      case "prompt.open":
        onOpenPrompt(message.key)
        break
      case "data.get": {
        const { id, key, option, values } = message
        void answerRequest(id, {
          key,
          ...(option === undefined ? {} : { option }),
          ...(values ? { values } : {}),
        })
        break
      }
      case "action.run":
        void answerAction(message.id, message.key, message.values)
        break
      case "model.run":
        void answerModel(message.id, message.key, message.text)
        break
      case "unreadable":
        portRef.current?.postMessage(unreadableAnswer(message.id, message.request))
        break
      case undefined:
        break
    }
  })

  // A layout effect, so the app is listening before the frame can load and announce itself.
  useLayoutEffect(() => {
    function handleMessage(event: MessageEvent) {
      const frame = frameRef.current?.contentWindow ?? null
      // One port per frame: a page the widget moved itself to announces itself too, and gets none.
      if (portRef.current || !frame || !isWidgetReady(event, frame)) {
        return
      }
      const channel = new MessageChannel()
      channel.port1.onmessage = (message) => {
        receive(message.data)
      }
      portRef.current = channel.port1
      // The frame's origin is opaque, so no narrower target origin exists. No data goes with it.
      frame.postMessage({ type: WIDGET_INIT_TYPE }, "*", [channel.port2])
      send("init")
      sendFonts()
    }
    window.addEventListener("message", handleMessage)
    document.fonts.addEventListener("loadingdone", sendFonts)
    return () => {
      window.removeEventListener("message", handleMessage)
      document.fonts.removeEventListener("loadingdone", sendFonts)
      portRef.current?.close()
      portRef.current = null
    }
  }, [frameRef])

  useEffect(() => {
    if (refresh.count > 0) {
      readAgain()
    }
  }, [refresh.count])

  useEffect(() => {
    send("context")
    const observer = new MutationObserver(() => {
      send("context")
    })
    observer.observe(document.documentElement, { attributeFilter: ["class"] })
    return () => {
      observer.disconnect()
    }
  }, [size])
}

function unreadableAnswer(id: string, request: "data" | "action" | "model"): WidgetAppMessage {
  switch (request) {
    case "action":
      return { type: "action.result", id, status: "failed" }
    case "model":
      return { type: "model.result", id, status: "failed" }
    case "data":
      return { type: "data.result", id, status: "error" }
  }
}
