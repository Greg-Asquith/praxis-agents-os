// apps/web/src/components/html/widget-frame.tsx

import { useRef } from "react"
import { useQuery, type QueryKey, type UseQueryOptions } from "@tanstack/react-query"

import { useFrameClick } from "@/components/html/use-frame-click"
import { useWidgetData, type ReadWidgetData } from "@/components/html/use-widget-data"
import { useWidgetLinks } from "@/components/html/use-widget-links"
import { useWidgetPort } from "@/components/html/use-widget-port"
import { useWidgetPrompts } from "@/components/html/use-widget-prompts"
import { ConfirmDialog } from "@/components/ui/confirm-dialog"
import type { SignedViewUrl } from "@/lib/signed-view-url"
import { cn } from "@/lib/utils"
import {
  WIDGET_FRAME_BOX_CLASS,
  type LiveKind,
  type LiveSettings,
  type WidgetReadStatus,
  type WidgetRefresh,
} from "@/lib/widgets"

// Matches the API's widget CSP: no popups, downloads, modals, or same-origin access. Never add one.
const WIDGET_FRAME_SANDBOX = "allow-scripts"
const NO_REFRESH: WidgetRefresh = { count: 0, force: false }

// Frames a signed widget, or an HTML Artifact that reads data, and gives it the one way it has to
// reach the app.
export function WidgetFrame<TKey extends QueryKey>({
  className,
  fill = false,
  kind = "widget",
  onRead,
  readData,
  refresh = NO_REFRESH,
  settings,
  title,
  viewUrlQuery,
}: {
  className?: string | undefined
  // True inside a card that has its own border and title. False gives the widget a box of its size.
  fill?: boolean
  kind?: LiveKind
  // Runs after each read of a source.
  onRead?: ((status: WidgetReadStatus) => void) | undefined
  readData: ReadWidgetData
  refresh?: WidgetRefresh | undefined
  settings: LiveSettings
  title: string
  viewUrlQuery: UseQueryOptions<SignedViewUrl, Error, SignedViewUrl, TKey>
}) {
  const { data, isError } = useQuery(viewUrlQuery)
  // The kit leaves little room at the top, so the frame's own padding evens it out.
  const boxClass = cn(
    fill || !settings.size
      ? "min-h-0 w-full flex-1"
      : cn(
          "box-content max-w-full shrink-0 rounded-lg border pt-2.5",
          WIDGET_FRAME_BOX_CLASS[settings.size]
        ),
    className
  )
  if (isError) {
    return (
      <div
        className={cn(
          "bg-card text-muted-foreground flex items-center justify-center text-center text-sm",
          boxClass
        )}
      >
        {kind === "artifact" ? "This Artifact" : "This widget"} couldn't load. Reload the page to
        try again.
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
      kind={kind}
      onRead={onRead}
      readData={readData}
      refresh={refresh}
      settings={settings}
      title={title}
      url={data.url}
    />
  )
}

function WidgetDocument({
  className,
  kind,
  onRead,
  readData,
  refresh,
  settings,
  title,
  url,
}: {
  className: string
  kind: LiveKind
  onRead: ((status: WidgetReadStatus) => void) | undefined
  readData: ReadWidgetData
  refresh: WidgetRefresh
  settings: LiveSettings
  title: string
  url: string
}) {
  const frameRef = useRef<HTMLIFrameElement>(null)
  const frameClick = useFrameClick(frameRef)
  const { closeExternalLink, externalUrl, openLink } = useWidgetLinks(frameClick)
  const openPrompt = useWidgetPrompts({
    prompts: settings.prompts,
    takeFrameClick: frameClick.takeFrameClick,
  })
  const getData = useWidgetData({
    canLookUp: frameClick.hasFrameClick,
    kind,
    onRead,
    readData,
    refreshCount: refresh.count,
    settings,
  })
  useWidgetPort({
    frameRef,
    getData,
    inputs: Object.fromEntries(
      settings.sources.flatMap((source) =>
        source.inputs?.length ? [[source.key, source.inputs]] : []
      )
    ),
    onOpenLink: openLink,
    onOpenPrompt: openPrompt,
    refresh,
    size: settings.size,
  })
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
