// apps/web/tests/features/brand-kits/brand-choice.test.ts

import { expect, it } from "vitest"

import { automaticBrandKit } from "@/features/brand-kits/brand-choice"
import type { BrandKit, BrandKitListResponse } from "@/features/brand-kits/types"

function kit(id: string, scope: BrandKit["scope"] = "workspace"): BrandKit {
  return {
    id,
    scope,
    name: `Kit ${id}`,
    status: "confirmed",
    colours: [],
    fonts: [],
    voice: { tone: "", use: [], avoid: [] },
    rules: { do: [], dont: [] },
    imagery: "",
    logos: [],
    guide_logos: [],
    source_file: null,
    extraction_status: null,
    extraction_error: null,
    can_edit: false,
    created_at: "",
    updated_at: "",
  }
}

const master = kit("m", "platform")

it("picks the kit the server uses when none is named", () => {
  const pick = (options: BrandKitListResponse) => automaticBrandKit(options)?.id ?? null
  expect(pick({ master, kits: [] })).toBe("m")
  expect(pick({ master, kits: [kit("a")] })).toBe("a")
  expect(pick({ master, kits: [kit("a"), kit("b")] })).toBeNull()
})
