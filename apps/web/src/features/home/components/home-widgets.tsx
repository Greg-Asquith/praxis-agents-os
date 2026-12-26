// apps/web/src/features/home/components/home-widgets.tsx

import { useState } from "react"
import { PlusIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { useChangeHomeWidgetsMutation } from "@/features/home/api/change-home-widgets"
import { HomeSection } from "@/features/home/components/home-section"
import { HomeWidgetCard } from "@/features/home/components/home-widget-card"
import { HomeWidgetsMenu } from "@/features/home/components/home-widgets-menu"
import { NewWidgetDialog } from "@/features/home/components/new-widget-dialog"
import type { HomeWidget } from "@/features/home/types"
import { useHomeWidgets } from "@/features/home/use-home-widgets"
import { keepDocumentOrder, type WidgetLayoutChange } from "@/features/home/widget-layout"
import { getErrorMessage } from "@/lib/api/errors"

export function HomeWidgets({ canSetDefault }: { canSetDefault: boolean }) {
  const { followsDefault, isError, items, refetch } = useHomeWidgets()
  const changeMutation = useChangeHomeWidgetsMutation()
  const [isDialogOpen, setIsDialogOpen] = useState(false)
  return (
    <HomeSection
      action={
        <div className="flex items-center gap-1">
          <Button
            onClick={() => {
              setIsDialogOpen(true)
            }}
            size="sm"
            type="button"
            variant="ghost"
          >
            <PlusIcon data-icon="inline-start" />
            New Widget
          </Button>
          <HomeWidgetsMenu canSetDefault={canSetDefault} />
        </div>
      }
      description={
        followsDefault && items?.length
          ? "Chosen for this workspace. Change them and your Home becomes your own."
          : "Small views your agents build for you"
      }
      title="Widgets"
    >
      {changeMutation.error ? (
        <p className="text-destructive mb-2 text-xs" role="alert">
          {getErrorMessage(changeMutation.error)}
        </p>
      ) : null}
      {items?.length ? <WidgetGrid items={items} onChange={changeMutation.mutate} /> : null}
      {items?.length === 0 ? (
        <p className="text-muted-foreground text-sm">
          No widgets yet. Click New Widget to ask an agent for one, or to add one from this
          workspace.
        </p>
      ) : null}
      {!items && !isError ? (
        <Skeleton aria-label="Loading your widgets" className="h-44 rounded-lg" role="status" />
      ) : null}
      {isError ? (
        <div className="flex flex-wrap items-center gap-2 text-sm" role="alert">
          <p className="text-muted-foreground">Your widgets couldn&apos;t load.</p>
          <Button
            onClick={() => {
              void refetch()
            }}
            size="sm"
            type="button"
            variant="outline"
          >
            Try Again
          </Button>
        </div>
      ) : null}
      <NewWidgetDialog onOpenChange={setIsDialogOpen} open={isDialogOpen} />
    </HomeSection>
  )
}

function WidgetGrid({
  items,
  onChange,
}: {
  items: HomeWidget[]
  onChange: (change: WidgetLayoutChange) => void
}) {
  const [draggingId, setDraggingId] = useState<string | null>(null)
  const [documentOrder, setDocumentOrder] = useState<string[]>([])
  const ids = items.map((item) => item.artifact_id)
  const order = keepDocumentOrder(documentOrder, ids)
  if (order !== documentOrder) {
    setDocumentOrder(order)
  }
  // reading-flow keeps the keyboard and screen readers in the order shown, where supported.
  return (
    <ul className="grid auto-rows-44 grid-cols-1 gap-4 [reading-flow:grid-order] sm:grid-cols-2 xl:grid-cols-4">
      {order.map((id) => {
        const index = ids.indexOf(id)
        const widget = items[index]
        return widget ? (
          <HomeWidgetCard
            draggingId={draggingId}
            index={index}
            isLast={index === items.length - 1}
            key={id}
            onChange={onChange}
            onDragChange={setDraggingId}
            widget={widget}
          />
        ) : null
      })}
    </ul>
  )
}
