// apps/web/tests/features/conversations/components/tools/brand/brand-palette.test.ts

import { describe, expect, it } from "vitest"

import { brandPalette } from "@/features/conversations/components/tools/brand/brand-palette"

describe("brandPalette", () => {
  it("merges repeated hexes under the most important role and keeps a real name", () => {
    const palette = brandPalette([
      { hex: "#bc936f", name: "Secondary colour 1 (unnamed)", role: "secondary" },
      { hex: "#758E7F", name: "Storm Green", role: "primary" },
      { hex: "#BC936F", name: "Secondary colour 2 (unnamed)", role: "secondary" },
      { hex: "#BC936F", name: "Tan", role: "accent" },
    ])

    expect(palette).toEqual([
      { role: "primary", colours: [{ hex: "#758E7F", name: "Storm Green" }] },
      { role: "secondary", colours: [{ hex: "#BC936F", name: "Tan" }] },
    ])
  })
})
