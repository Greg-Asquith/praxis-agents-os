// apps/web/src/features/brand-kits/components/brand-swatches.tsx

import { normaliseHex } from "@/features/brand-kits/components/brand-kit-form-model"
import { cn } from "@/lib/utils"

type SwatchColour = { hex: string; name: string }

// Small round dots in the kit's colours; decorative beside the kit's name.
export function BrandSwatches({
  className,
  colours,
  limit = 4,
}: {
  className?: string
  colours: SwatchColour[]
  limit?: number
}) {
  if (colours.length === 0) return null
  return (
    <span aria-hidden className={cn("flex shrink-0 items-center -space-x-1", className)}>
      {colours.slice(0, limit).map((colour) => (
        <span
          className="border-background size-3 rounded-full border"
          key={`${colour.name}-${colour.hex}`}
          style={{ backgroundColor: colour.hex }}
        />
      ))}
    </span>
  )
}

// Every colour as a square, for the kit list and the editor, where a value may be half typed.
export function BrandSwatchRow({ colours }: { colours: readonly { hex: string; name: string }[] }) {
  if (colours.length === 0) return <span>No colours yet</span>
  return (
    <span className="flex items-center gap-1">
      {colours.map((colour, index) => (
        <span
          className="size-4 shrink-0 rounded-sm border"
          key={`${colour.hex}-${String(index)}`}
          style={{ backgroundColor: normaliseHex(colour.hex) ?? "transparent" }}
          title={`${colour.name} ${colour.hex}`}
        />
      ))}
    </span>
  )
}
