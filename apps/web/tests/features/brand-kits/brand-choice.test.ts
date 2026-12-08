// apps/web/tests/features/brand-kits/brand-choice.test.ts

import { expect, it } from "vitest"

import { automaticBrandLabel } from "@/features/brand-kits/brand-choice"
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

it("labels Automatic with the kit the server will pick", () => {
  const label = (options: BrandKitListResponse) => automaticBrandLabel(options)
  expect(label({ master, kits: [] })).toBe("Automatic · Kit m")
  expect(label({ master, kits: [kit("a")] })).toBe("Automatic · Kit a")
  expect(label({ master, kits: [kit("a"), kit("b")] })).toBe("Automatic · No Brand")
})
