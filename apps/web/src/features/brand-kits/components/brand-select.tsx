// apps/web/src/features/brand-kits/components/brand-select.tsx

import { Badge } from "@/components/ui/badge"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { automaticBrandKit, automaticBrandLabel } from "@/features/brand-kits/brand-choice"
import { BrandSwatches } from "@/features/brand-kits/components/brand-swatches"
import type { BrandKit, BrandKitListResponse } from "@/features/brand-kits/types"

const AUTOMATIC = "auto"

function KitLabel({ kit }: { kit: BrandKit }) {
  return (
    <span className="flex min-w-0 items-center gap-1.5">
      <BrandSwatches colours={kit.colours} />
      <span className="truncate">{kit.name}</span>
      {kit.scope === "platform" ? <Badge variant="outline">Master</Badge> : null}
    </span>
  )
}

// A kit ID, or null for Automatic.
export function BrandSelect({
  id,
  onChange,
  options,
  value,
}: {
  id?: string
  onChange: (kitId: string | null) => void
  options: BrandKitListResponse
  value: string | null
}) {
  const automaticKit = automaticBrandKit(options)
  const kits = options.master ? [options.master, ...options.kits] : options.kits
  // A kit that is no longer confirmed shows as Automatic, which is what runs will use.
  const selected = kits.some((kit) => kit.id === value) ? (value ?? AUTOMATIC) : AUTOMATIC
  return (
    <Select
      onValueChange={(next) => {
        if (typeof next === "string") onChange(next === AUTOMATIC ? null : next)
      }}
      value={selected}
    >
      <SelectTrigger aria-label="Brand" className="w-full" id={id} size="sm">
        <SelectValue className="truncate" />
      </SelectTrigger>
      <SelectContent align="start">
        <SelectItem value={AUTOMATIC}>
          <span className="flex min-w-0 items-center gap-1.5">
            {automaticKit ? <BrandSwatches colours={automaticKit.colours} /> : null}
            <span className="truncate">{automaticBrandLabel(options)}</span>
          </span>
        </SelectItem>
        {kits.map((kit) => (
          <SelectItem key={kit.id} value={kit.id}>
            <KitLabel kit={kit} />
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}
