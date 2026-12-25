// apps/web/src/features/home/components/home-widget-menu.tsx

import { useState } from "react"
import { useNavigate } from "@tanstack/react-router"
import { EllipsisIcon } from "lucide-react"

import { WidgetSourceList } from "@/components/html/widget-source-list"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import type { HomeWidget } from "@/features/home/types"
import type { WidgetLayoutChange } from "@/features/home/widget-layout"
import {
  REFRESH_RATES,
  WIDGET_SIZE_LABELS,
  WIDGET_SIZES,
  refreshRateLabel,
  type WidgetSize,
} from "@/lib/widgets"

const AS_BUILT = "as-built"

export function HomeWidgetMenu({
  index,
  isLast,
  onChange,
  onRefresh,
  widget,
}: {
  index: number
  isLast: boolean
  onChange: (change: WidgetLayoutChange) => void
  onRefresh: () => void
  widget: HomeWidget
}) {
  const navigate = useNavigate()
  const [showsReads, setShowsReads] = useState(false)
  const { artifact_id: artifactId, conversation_id: conversationId } = widget
  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger
          render={
            <Button aria-label={`Options for ${widget.title}`} size="icon-xs" variant="ghost" />
          }
        >
          <EllipsisIcon />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-48">
          <DropdownMenuGroup>
            <DropdownMenuLabel>Size</DropdownMenuLabel>
            <DropdownMenuRadioGroup
              onValueChange={(size: WidgetSize) => {
                onChange({ type: "resize", artifactId, size })
              }}
              value={widget.size}
            >
              {WIDGET_SIZES.map((size) => (
                <DropdownMenuRadioItem key={size} value={size}>
                  {WIDGET_SIZE_LABELS[size]}
                </DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
          </DropdownMenuGroup>
          {widget.sources.length > 0 ? (
            <>
              <DropdownMenuSeparator />
              <DropdownMenuItem onClick={onRefresh}>Refresh</DropdownMenuItem>
              <DropdownMenuSub>
                <DropdownMenuSubTrigger>Refresh Rate</DropdownMenuSubTrigger>
                <DropdownMenuSubContent>
                  <DropdownMenuRadioGroup
                    onValueChange={(value: string) => {
                      onChange({
                        type: "set_rate",
                        artifactId,
                        minutes: value === AS_BUILT ? null : Number(value),
                      })
                    }}
                    value={
                      widget.refresh_minutes === null ? AS_BUILT : String(widget.refresh_minutes)
                    }
                  >
                    <DropdownMenuRadioItem value={AS_BUILT}>As Built</DropdownMenuRadioItem>
                    {REFRESH_RATES.map((minutes) => (
                      <DropdownMenuRadioItem key={minutes} value={String(minutes)}>
                        {refreshRateLabel(minutes)}
                      </DropdownMenuRadioItem>
                    ))}
                  </DropdownMenuRadioGroup>
                </DropdownMenuSubContent>
              </DropdownMenuSub>
              <DropdownMenuItem
                onClick={() => {
                  setShowsReads(true)
                }}
              >
                What It Reads
              </DropdownMenuItem>
            </>
          ) : null}
          <DropdownMenuSeparator />
          <DropdownMenuItem
            disabled={index === 0}
            onClick={() => {
              onChange({ type: "place", artifactId, index: index - 1 })
            }}
          >
            Move Up
          </DropdownMenuItem>
          <DropdownMenuItem
            disabled={isLast}
            onClick={() => {
              onChange({ type: "place", artifactId, index: index + 1 })
            }}
          >
            Move Down
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          {widget.can_edit ? (
            <DropdownMenuItem
              onClick={() => {
                if (conversationId) {
                  void navigate({
                    params: { conversationId },
                    to: "/conversations/$conversationId",
                  })
                  return
                }
                // Someone else's conversation made it, so this starts one that names the widget.
                void navigate({
                  search: { prompt: `Change the Home widget "${widget.title}" so that ` },
                  to: "/conversations/new",
                })
              }}
            >
              Edit With Agent
            </DropdownMenuItem>
          ) : null}
          <DropdownMenuItem
            onClick={() => {
              void navigate({ params: { artifactId }, to: "/artifacts/$artifactId" })
            }}
          >
            Open
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem
            onClick={() => {
              onChange({ type: "remove", artifactId })
            }}
            variant="destructive"
          >
            Remove From Home
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <Dialog onOpenChange={setShowsReads} open={showsReads}>
        <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{widget.title}</DialogTitle>
          </DialogHeader>
          <WidgetSourceList refreshMinutes={widget.refresh_minutes} sources={widget.sources} />
        </DialogContent>
      </Dialog>
    </>
  )
}
