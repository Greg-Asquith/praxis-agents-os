// apps/web/src/features/home/components/home-widget-menu.tsx

import { useNavigate } from "@tanstack/react-router"
import { EllipsisIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import type { HomeWidget } from "@/features/home/types"
import type { WidgetLayoutChange } from "@/features/home/widget-layout"
import { WIDGET_SIZE_LABELS, WIDGET_SIZES, type WidgetSize } from "@/lib/widgets"

export function HomeWidgetMenu({
  index,
  isLast,
  onChange,
  widget,
}: {
  index: number
  isLast: boolean
  onChange: (change: WidgetLayoutChange) => void
  widget: HomeWidget
}) {
  const navigate = useNavigate()
  const { artifact_id: artifactId, conversation_id: conversationId } = widget
  return (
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
        <DropdownMenuSeparator />
        <DropdownMenuItem
          disabled={index === 0}
          onClick={() => {
            onChange({ type: "place", artifactId, index: index - 1 })
          }}
        >
          Move Earlier
        </DropdownMenuItem>
        <DropdownMenuItem
          disabled={isLast}
          onClick={() => {
            onChange({ type: "place", artifactId, index: index + 1 })
          }}
        >
          Move Later
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        {widget.can_edit ? (
          <DropdownMenuItem
            onClick={() => {
              if (conversationId) {
                void navigate({ params: { conversationId }, to: "/conversations/$conversationId" })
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
  )
}
