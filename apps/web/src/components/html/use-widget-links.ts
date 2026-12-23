// apps/web/src/components/html/use-widget-links.ts

import { useRef, useState, type RefObject } from "react"
import { useRouter } from "@tanstack/react-router"

import { resolveWidgetLink } from "@/lib/widget-links"

// How long a browser counts one click as the person acting.
const CLICK_LIFETIME_MS = 5_000

// Opens a widget's links, one for each click inside its frame. An address outside the app
// waits in externalUrl for the person to agree to it.
export function useWidgetLinks(frameRef: RefObject<HTMLIFrameElement | null>) {
  const router = useRouter()
  const [externalUrl, setExternalUrl] = useState<string | null>(null)
  const clickUsedAtRef = useRef(-Infinity)

  // The browser counts a click anywhere in the app, so the frame must also hold the focus.
  function takeFrameClick() {
    const now = performance.now()
    if (
      document.activeElement !== frameRef.current ||
      !navigator.userActivation.isActive ||
      now - clickUsedAtRef.current < CLICK_LIFETIME_MS
    ) {
      return false
    }
    clickUsedAtRef.current = now
    return true
  }

  function openLink(href: string) {
    const link = resolveWidgetLink(href)
    if (!link || externalUrl !== null || !takeFrameClick()) {
      return
    }
    if (link.kind === "app") {
      router.history.push(link.path)
    } else {
      setExternalUrl(link.url)
    }
  }

  function closeExternalLink(open: boolean) {
    if (open && externalUrl !== null) {
      window.open(externalUrl, "_blank", "noopener,noreferrer")
    }
    // The dialog's own click must not count as one in the frame.
    clickUsedAtRef.current = performance.now()
    setExternalUrl(null)
  }

  return { closeExternalLink, externalUrl, openLink }
}
