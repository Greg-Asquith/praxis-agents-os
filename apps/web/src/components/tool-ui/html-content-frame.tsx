// apps/web/src/components/tool-ui/html-content-frame.tsx

import { useEffect, useState } from "react"

import { EMAIL_PREVIEW_FRAME_PATH } from "@/lib/frame-messages"
import { useFrameChannel } from "@/lib/use-frame-channel"
import { cn } from "@/lib/utils"

const MIN_HEIGHT = 48

// Shows email HTML read-only. The server cleans the HTML with nh3 first. The
// frame runs on its own route in an opaque origin (allow-scripts, never
// allow-same-origin), cleans the HTML again with DOMPurify, and its CSP lets
// only our own script run, so remote images load without widening the app's
// policy. It reports its height, and the frame grows to fit up to maxHeight.
export function HtmlContentFrame({
  className,
  html,
  maxHeight = 480,
  title,
}: {
  className?: string
  html: string
  maxHeight?: number
  title: string
}) {
  const [height, setHeight] = useState(MIN_HEIGHT)
  const { frameRef, post } = useFrameChannel((message, reply) => {
    if (message.type === "ready") {
      reply({ type: "load", html, readOnly: true, placeholders: null })
    } else if (message.type === "height") {
      setHeight(Math.min(Math.max(message.px, MIN_HEIGHT), maxHeight))
    }
  })

  useEffect(() => {
    post({ type: "load", html, readOnly: true, placeholders: null })
  }, [html, post])

  return (
    <iframe
      className={cn("block w-full bg-white", className)}
      ref={frameRef}
      sandbox="allow-scripts"
      src={EMAIL_PREVIEW_FRAME_PATH}
      style={{ height }}
      title={title}
    />
  )
}
