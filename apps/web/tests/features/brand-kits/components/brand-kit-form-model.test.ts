// apps/web/tests/features/brand-kits/components/brand-kit-form-model.test.ts

import { describe, expect, it } from "vitest"

import {
  addLogo,
  buildBrandKitPayload,
  editColour,
  initialBrandKitFormState,
  normaliseHex,
  unfilledGuideLogos,
  validateBrandKitFormState,
} from "@/features/brand-kits/components/brand-kit-form-model"
import type { BrandKit } from "@/features/brand-kits/types"

const kit: BrandKit = {
  id: "kit-1",
  scope: "workspace",
  name: "Acme",
  status: "confirmed",
  colours: [{ name: "Ink", hex: "#101820", role: "text", estimated: true }],
  fonts: [{ family: "Brand Sans", role: "heading", fallback: null }],
  voice: { tone: "Warm", use: ["you"], avoid: [] },
  rules: { do: [], dont: ["Stretch the logo"] },
  imagery: "",
  logos: [
    {
      id: "logo-1",
      file_id: "file-1",
      revision_id: "revision-1",
      file_name: "logo.png",
      variant: "primary",
      shape: "square",
      is_latest: false,
    },
  ],
  guide_logos: [
    { variant: "primary", shape: "square", description: "Full colour", page: 3 },
    { variant: "on_dark", shape: "landscape", description: "White", page: 4 },
  ],
  source_file: { id: "guide-1", name: "guide.pdf" },
  extraction_status: null,
  extraction_error: null,
  can_edit: true,
  created_at: "2026-12-08T09:00:00Z",
  updated_at: "2026-12-08T09:00:00Z",
}

describe("brand kit form model", () => {
  it("normalises short and unprefixed hex values and rejects others", () => {
    expect(normaliseHex("#f0a")).toBe("#FF00AA")
    expect(normaliseHex(" 1a2b3c ")).toBe("#1A2B3C")
    expect(normaliseHex("blue")).toBeNull()
  })

  it("keeps pinned logos and the guide, and turns lines into lists", () => {
    const initial = initialBrandKitFormState(kit)
    const state = {
      ...initial,
      colours: initial.colours.map((colour) => ({ ...colour, hex: "abc" })),
      use: "you\n\n  we  \n",
      logos: [
        ...initial.logos,
        ...initial.logos.map((logo) => ({ ...logo, key: 1, fileId: "file-2", revisionId: null })),
      ],
    }

    const payload = buildBrandKitPayload(state, "draft")

    expect(payload.colours[0]?.hex).toBe("#AABBCC")
    expect(payload.voice.use).toEqual(["you", "we"])
    expect(payload.logos).toEqual([
      { file_id: "file-1", revision_id: "revision-1", variant: "primary", shape: "square" },
      { file_id: "file-2", variant: "primary", shape: "square" },
    ])
    expect(payload.source_file_id).toBe("guide-1")
  })

  it("clears a colour's estimated flag only when its value changes", () => {
    const [colour] = initialBrandKitFormState(kit).colours
    if (!colour) throw new Error("expected a colour")
    expect(editColour(colour, { name: "Night" }).estimated).toBe(true)
    expect(editColour(colour, { hex: "#000000" }).estimated).toBe(false)
  })

  it("lists only the guide's logo versions the kit has no logo for", () => {
    const state = initialBrandKitFormState(kit)
    expect(unfilledGuideLogos(kit.guide_logos, state.logos).map((slot) => slot.variant)).toEqual([
      "on_dark",
    ])
  })

  it("keeps both logos when two are added one after the other", () => {
    const first = addLogo(initialBrandKitFormState(kit), { id: "file-2", name: "mark.png" })
    const second = addLogo(first, { id: "file-3", name: "dark.png" })

    expect(second.logos.map((logo) => logo.fileId)).toEqual(["file-1", "file-2", "file-3"])
    expect(new Set(second.logos.map((logo) => logo.key)).size).toBe(3)
  })

  it("flags a colour that isn't hex", () => {
    const initial = initialBrandKitFormState(kit)
    const state = {
      ...initial,
      colours: initial.colours.map((colour) => ({ ...colour, hex: "#12" })),
    }
    expect(validateBrandKitFormState(state).map((entry) => entry.fieldId)).toEqual([
      "brand-colour-0",
    ])
  })
})
