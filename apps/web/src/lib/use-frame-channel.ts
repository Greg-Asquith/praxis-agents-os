// apps/web/src/lib/use-frame-channel.ts

import { useCallback, useEffect, useEffectEvent, useRef, useState } from "react"

import { readFrameMessage, type FrameMessage, type ParentMessage } from "@/lib/frame-messages"

// Omit on each member, so the union stays discriminated by type.
type WithoutChannel<Message> = Message extends ParentMessage ? Omit<Message, "channel"> : never
type OutgoingMessage = WithoutChannel<ParentMessage>
type Post = (message: OutgoingMessage) => void

// Talks to one email frame. Only messages from that frame's window, carrying
// this card's random channel id, reach onMessage.
export function useFrameChannel(onMessage: (message: FrameMessage, post: Post) => void) {
  const frameRef = useRef<HTMLIFrameElement>(null)
  const [channel] = useState(() => crypto.randomUUID())

  // The frame has an opaque origin, so there is no origin to target.
  const post = useCallback<Post>(
    (message) => {
      frameRef.current?.contentWindow?.postMessage({ ...message, channel }, "*")
    },
    [channel]
  )
  const handle = useEffectEvent((message: FrameMessage) => {
    onMessage(message, post)
  })

  useEffect(() => {
    const listener = (event: MessageEvent) => {
      const message = readFrameMessage(event, frameRef.current?.contentWindow ?? null, channel)
      if (message) {
        handle(message)
      }
    }
    window.addEventListener("message", listener)
    return () => {
      window.removeEventListener("message", listener)
    }
  }, [channel])

  return { frameRef, post }
}
