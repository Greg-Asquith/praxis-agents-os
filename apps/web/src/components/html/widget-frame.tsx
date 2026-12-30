// apps/web/src/components/html/widget-frame.tsx

import { useRef, useState } from "react"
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
  type ArtifactActionStatus,
  type ArtifactModelAnswer,
  type LiveKind,
  type LiveSettings,
  type WidgetInput,
  type WidgetInputValue,
  type WidgetReadStatus,
  type WidgetRefresh,
} from "@/lib/widgets"

// Matches the API's widget CSP: no popups, downloads, modals, or same-origin access. Never add one.
const WIDGET_FRAME_SANDBOX = "allow-scripts"
const NO_REFRESH: WidgetRefresh = { count: 0, force: false }

// Asks the app for one declared change. isOpen says whether the frame that asked is still shown.
export type RunFrameAction = (request: {
  key: string
  values: Record<string, WidgetInputValue>
  isOpen: () => boolean
}) => Promise<ArtifactActionStatus>

// Asks the workspace's model with one declared request and the text the frame sent.
export type RunFrameModelCall = (request: {
  key: string
  text: string
}) => Promise<ArtifactModelAnswer>

// Frames a signed widget, or an HTML Artifact that reads data, and gives it the one way it has to
// reach the app.
export function WidgetFrame<TKey extends QueryKey>({
  className,
  fill = false,
  kind = "widget",
  onAction,
  onModelCall,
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
  // Without it, the frame refuses every change. Only an Artifact can make one.
  onAction?: RunFrameAction | undefined
  // Without it, the frame refuses every request to a model. Only an Artifact can make one.
  onModelCall?: RunFrameModelCall | undefined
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
      onAction={onAction}
      onModelCall={onModelCall}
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
  onAction,
  onModelCall,
  onRead,
  readData,
  refresh,
  settings,
  title,
  url,
}: {
  className: string
  kind: LiveKind
  onAction: RunFrameAction | undefined
  onModelCall: RunFrameModelCall | undefined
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
  // A change that went through reads every source again, as a refresh does.
  const [changeCount, setChangeCount] = useState(0)
  const allRefresh = { count: refresh.count + changeCount, force: refresh.force }
  const getData = useWidgetData({
    canLookUp: frameClick.hasFrameClick,
    kind,
    onRead,
    readData,
    refreshCount: allRefresh.count,
    settings,
  })

  async function runAction(key: string, values: Record<string, WidgetInputValue>) {
    const declared = settings.actions?.some((action) => action.key === key)
    if (kind !== "artifact" || !onAction || !declared || !frameClick.takeFrameClick()) {
      return "unavailable"
    }
    const status = await onAction({ key, values, isOpen: () => frameRef.current !== null })
    // The person's clicks on the approval must not count as one in the frame.
    frameClick.spendClick()
    if (status === "done") {
      setChangeCount((count) => count + 1)
    }
    return status
  }

  // One click makes one request, so a script can't spend the workspace's budget by itself.
  async function runModel(key: string, text: string): Promise<ArtifactModelAnswer> {
    const declared = settings.model_calls?.some((call) => call.key === key)
    if (kind !== "artifact" || !onModelCall || !declared || !frameClick.takeFrameClick()) {
      return { status: "unavailable" }
    }
    return onModelCall({ key, text })
  }

  useWidgetPort({
    actions: inputsByKey(settings.actions ?? []),
    frameRef,
    getData,
    inputs: inputsByKey(settings.sources),
    onOpenLink: openLink,
    onOpenPrompt: openPrompt,
    refresh: allRefresh,
    runAction,
    runModel,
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

function inputsByKey(items: { key: string; inputs?: WidgetInput[] }[]) {
  return Object.fromEntries(
    items.flatMap((item) => (item.inputs?.length ? [[item.key, item.inputs]] : []))
  )
}
