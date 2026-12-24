// apps/web/src/components/html/use-widget-links.ts

import { useState } from "react"
import { useRouter } from "@tanstack/react-router"

import type { useFrameClick } from "@/components/html/use-frame-click"
import { resolveWidgetLink } from "@/lib/widget-links"

// Opens a widget's links, one for each click inside its frame. An address outside the app
// waits in externalUrl for the person to agree to it.
export function useWidgetLinks({ spendClick, takeFrameClick }: ReturnType<typeof useFrameClick>) {
  const router = useRouter()
  const [externalUrl, setExternalUrl] = useState<string | null>(null)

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
    spendClick()
    setExternalUrl(null)
  }

  return { closeExternalLink, externalUrl, openLink }
}
