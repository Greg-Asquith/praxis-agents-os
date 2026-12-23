// apps/web/src/components/html/widget-frame.tsx

import { useRef } from "react"
import { useQuery, type QueryKey, type UseQueryOptions } from "@tanstack/react-query"

import { useWidgetLinks } from "@/components/html/use-widget-links"
import { useWidgetPort } from "@/components/html/use-widget-port"
import { ConfirmDialog } from "@/components/ui/confirm-dialog"
import type { SignedViewUrl } from "@/lib/signed-view-url"
import { cn } from "@/lib/utils"
import { WIDGET_FRAME_BOX_CLASS, type WidgetSize } from "@/lib/widgets"

// Matches the API's widget CSP: no popups, downloads, modals, or same-origin access. Never add one.
const WIDGET_FRAME_SANDBOX = "allow-scripts"

// Frames a signed widget and gives it the one way it has to reach the app.
export function WidgetFrame<TKey extends QueryKey>({
  fill = false,
  size,
  title,
  viewUrlQuery,
}: {
  // True inside a card that has its own border and title. False gives the widget a box of its size.
  fill?: boolean
  size: WidgetSize
  title: string
  viewUrlQuery: UseQueryOptions<SignedViewUrl, Error, SignedViewUrl, TKey>
}) {
  const { data, isError } = useQuery(viewUrlQuery)
  // The kit leaves little room at the top, so the frame's own padding evens it out.
  const boxClass = fill
    ? "min-h-0 w-full flex-1"
    : cn("box-content max-w-full shrink-0 rounded-lg border pt-2.5", WIDGET_FRAME_BOX_CLASS[size])
  if (isError) {
    return (
      <div
        className={cn(
          "bg-card text-muted-foreground flex items-center justify-center text-center text-sm",
          boxClass
        )}
      >
        This widget couldn't load. Reload the page to try again.
      </div>
    )
  }
  if (!data) {
    return <div className={cn("bg-muted/30 animate-pulse", boxClass)} />
  }
  // A new URL gets a new frame, so the old page can't claim the new page's port.
  return (
    <WidgetDocument
      className={cn("bg-card", boxClass)}
      key={data.url}
      size={size}
      title={title}
      url={data.url}
    />
  )
}

function WidgetDocument({
  className,
  size,
  title,
  url,
}: {
  className: string
  size: WidgetSize
  title: string
  url: string
}) {
  const frameRef = useRef<HTMLIFrameElement>(null)
  const { closeExternalLink, externalUrl, openLink } = useWidgetLinks(frameRef)
  useWidgetPort({ frameRef, onOpenLink: openLink, size })
  return (
    <>
      <iframe
        className={className}
        ref={frameRef}
        sandbox={WIDGET_FRAME_SANDBOX}
        src={url}
        title={title}
      />
      <ConfirmDialog
        confirmLabel="Open Link"
        description={
          <>
            This link leaves the app and opens in a new tab:
            <span className="text-foreground mt-2 block max-h-40 overflow-auto text-xs break-all">
              {externalUrl}
            </span>
          </>
        }
        onConfirm={() => {
          closeExternalLink(true)
        }}
        onOpenChange={(open) => {
          if (!open) {
            closeExternalLink(false)
          }
        }}
        open={externalUrl !== null}
        // Chromium keeps reporting a frame that is handed the focus back as the focused one,
        // whichever widget is clicked next, so links in the others would stop working.
        returnFocus={false}
        title="Open This Link?"
        variant="default"
      />
    </>
  )
}
