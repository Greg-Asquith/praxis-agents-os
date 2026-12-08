// apps/web/src/features/brand-kits/brand-choice.ts

import type { BrandKit, BrandKitListResponse } from "@/features/brand-kits/types"

export type BrandOptions = { master: BrandKit | null; kits: BrandKit[] }

// Agents never see drafts, so the menu offers confirmed kits only.
export function confirmedBrandOptions(list: BrandKitListResponse | undefined): BrandOptions {
  return {
    master: list?.master?.status === "confirmed" ? list.master : null,
    kits: (list?.kits ?? []).filter((kit) => kit.status === "confirmed"),
  }
}

export function hasBrandOptions(options: BrandOptions) {
  return options.master !== null || options.kits.length > 0
}

// The kit a run uses when none is named: the master when the workspace has no kits,
// the only kit when there is one, otherwise none.
export function automaticBrandKit(options: BrandOptions): BrandKit | null {
  if (options.kits.length === 0) return options.master
  return options.kits.length === 1 ? (options.kits[0] ?? null) : null
}

export function automaticBrandLabel(options: BrandOptions) {
  const kit = automaticBrandKit(options)
  return kit ? `Automatic · ${kit.name}` : "Automatic · No Brand"
}
