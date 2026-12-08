// apps/web/tests/features/conversations/native-tools/brand-kit-tools.test.ts

import { describe, expect, it } from "vitest"

import { brandKitToolResult } from "@/features/conversations/native-tools/brand-kit-tools"

const kit = {
  id: "kit-1",
  name: "Acme",
  is_master: false,
  colours: [{ name: "Ink", hex: "#101820", role: "text" }],
  fonts: [{ family: "Brand Sans", role: "heading", fallback: null }],
  logos: [{ file_id: "file-1", name: "logo.png", variant: "on_dark", shape: "square" }],
  voice: { tone: "Warm", use: ["you", 7], avoid: [] },
  rules: { do: [], dont: ["Stretch the logo"] },
  imagery: "",
}

describe("brandKitToolResult", () => {
  it("reads a wrapped result, and one kept from before the result said how the brand was settled", () => {
    const result = brandKitToolResult({
      return_value: { kit, kits: [{ id: "kit-2", name: "Globex", is_master: true }] },
    })

    expect(result?.kit?.logos).toEqual([
      { fileId: "file-1", name: "logo.png", variant: "on_dark", shape: "square" },
    ])
    expect(result?.kit?.voice.use).toEqual(["you"])
    expect(result?.kits).toEqual([{ id: "kit-2", name: "Globex", isMaster: true }])
    expect(result?.mode).toBe("unknown")
  })

  it("tells a workspace with no kits apart from a run that never asks", () => {
    expect(brandKitToolResult({ kit: null, mode: null, kits: [] })?.mode).toBe("no_kits")
    expect(brandKitToolResult({ kit: null, mode: "unattended", kits: [] })?.mode).toBe("unattended")
    expect(brandKitToolResult({ kit: null, mode: "everything", kits: [] })?.mode).toBe("unknown")
  })

  it("rejects a result with a malformed kit", () => {
    expect(brandKitToolResult({ kits: [] })).toBeNull()
    expect(
      brandKitToolResult({ kit: { ...kit, colours: [{ name: "Ink", hex: "red", role: "text" }] } })
    ).toBeNull()
    expect(
      brandKitToolResult({ kit: { ...kit, logos: [{ ...kit.logos[0], variant: "sideways" }] } })
    ).toBeNull()
    expect(brandKitToolResult({ kit: null, kits: [{ id: 4, name: "Globex" }] })).toBeNull()
  })
})
