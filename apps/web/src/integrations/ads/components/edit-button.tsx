// apps/web/src/integrations/ads/components/edit-button.tsx

import { PencilIcon } from "lucide-react"

import { Button } from "@/components/ui/button"

/** The button on a table row that opens that row's settings in a modal. */
export function EditButton({
  label = "Edit",
  name,
  onClick,
}: {
  label?: string
  // What the row is, for screen readers: "Edit London ad set".
  name: string
  onClick: () => void
}) {
  return (
    <Button
      aria-label={`${label} ${name}`}
      onClick={(event) => {
        // Rows often select on click; editing shouldn't.
        event.stopPropagation()
        onClick()
      }}
      size="sm"
      type="button"
      variant="outline"
    >
      <PencilIcon data-icon="inline-start" />
      {label}
    </Button>
  )
}
