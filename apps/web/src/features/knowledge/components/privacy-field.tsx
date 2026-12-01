// apps/web/src/features/knowledge/components/privacy-field.tsx

import { useId } from "react"

import { Label } from "@/components/ui/label"
import { Switch } from "@/components/ui/switch"

export function PrivacyField({
  checked,
  onCheckedChange,
  sharedDescription,
}: {
  checked: boolean
  onCheckedChange: (checked: boolean) => void
  sharedDescription?: string
}) {
  const inputId = useId()

  return (
    <div className="flex items-center justify-between gap-4">
      <div className="grid gap-0.5">
        <Label htmlFor={inputId}>Private</Label>
        <p className="text-muted-foreground text-xs">
          {checked ? "Only visible to you." : (sharedDescription ?? "Visible to the workspace.")}
        </p>
      </div>
      <Switch checked={checked} id={inputId} onCheckedChange={onCheckedChange} />
    </div>
  )
}
