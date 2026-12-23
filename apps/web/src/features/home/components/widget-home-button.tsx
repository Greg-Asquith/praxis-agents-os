// apps/web/src/features/home/components/widget-home-button.tsx

import { Button } from "@/components/ui/button"
import { useAddHomeWidgetMutation } from "@/features/home/api/add-home-widget"
import { useChangeHomeWidgetsMutation } from "@/features/home/api/change-home-widgets"
import { useHomeWidgets } from "@/features/home/use-home-widgets"
import { getErrorMessage } from "@/lib/api/errors"

// Puts one widget on the person's own Home, or takes it off.
export function WidgetHomeButton({ artifactId }: { artifactId: string }) {
  const { items, maxItems } = useHomeWidgets()
  const addMutation = useAddHomeWidgetMutation()
  const changeMutation = useChangeHomeWidgetsMutation()
  if (!items) {
    return null
  }
  const isOnHome = items.some((item) => item.artifact_id === artifactId)
  const isFull = !isOnHome && items.length >= maxItems
  const error = addMutation.error ?? changeMutation.error
  return (
    <div className="flex flex-col gap-1 md:items-end">
      <Button
        disabled={addMutation.isPending || changeMutation.isPending || isFull}
        onClick={() => {
          addMutation.reset()
          changeMutation.reset()
          if (isOnHome) {
            changeMutation.mutate({ type: "remove", artifactId })
          } else {
            addMutation.mutate(artifactId)
          }
        }}
        size="sm"
        type="button"
        variant={isOnHome ? "outline" : "default"}
      >
        {isOnHome ? "Remove From Home" : "Add To Home"}
      </Button>
      {isFull ? (
        <p className="text-muted-foreground text-xs">
          Your Home is full. Remove a widget to add this one.
        </p>
      ) : null}
      {error ? (
        <p className="text-destructive text-xs" role="alert">
          {getErrorMessage(error)}
        </p>
      ) : null}
    </div>
  )
}
