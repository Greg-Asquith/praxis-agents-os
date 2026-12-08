// apps/web/src/features/brand-kits/components/brand-swatches.tsx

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
