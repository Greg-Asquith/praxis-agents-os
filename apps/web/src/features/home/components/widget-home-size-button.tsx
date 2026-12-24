// apps/web/src/features/home/components/widget-home-size-button.tsx

import { Button } from "@/components/ui/button"
import { useChangeHomeWidgetsMutation } from "@/features/home/api/change-home-widgets"
import { useHomeWidgets } from "@/features/home/use-home-widgets"
import { getErrorMessage } from "@/lib/api/errors"
import { WIDGET_SIZE_LABELS, type WidgetSize } from "@/lib/widgets"

// Home keeps the size the person chose there, so a new size reaches it only when they ask.
export function WidgetHomeSizeButton({
  artifactId,
  size,
}: {
  artifactId: string
  size: WidgetSize
}) {
  const { items } = useHomeWidgets()
  const changeMutation = useChangeHomeWidgetsMutation()
  const onHome = items?.find((item) => item.artifact_id === artifactId)
  if (!onHome || (onHome.size === size && !changeMutation.isPending)) {
    return null
  }
  return (
    <div className="flex flex-col gap-1 md:items-end">
      <Button
        disabled={changeMutation.isPending}
        onClick={() => {
          changeMutation.mutate({ type: "resize", artifactId, size })
        }}
        size="sm"
        type="button"
      >
        Make It {WIDGET_SIZE_LABELS[size]} On Home
      </Button>
      {changeMutation.error ? (
        <p className="text-destructive text-xs" role="alert">
          {getErrorMessage(changeMutation.error)}
        </p>
      ) : null}
    </div>
  )
}
