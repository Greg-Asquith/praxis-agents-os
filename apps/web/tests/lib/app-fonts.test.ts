// apps/web/tests/lib/app-fonts.test.ts
// @vitest-environment jsdom

import { afterEach, expect, it, vi } from "vitest"

import { findAppFonts } from "@/lib/app-fonts"

class FakeFontFaceRule {
  parentStyleSheet = { href: "https://app.example.com/assets/index.css" }
  style: { getPropertyValue: (name: string) => string }
  constructor(values: Record<string, string>) {
    this.style = { getPropertyValue: (name) => values[name] ?? "" }
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
  document.documentElement.style.fontFamily = ""
})

it("finds only the main font's files that the app has loaded", () => {
  const rule = (family: string, file: string, range: string) =>
    new FakeFontFaceRule({
      "font-family": `"${family}"`,
      "font-weight": "100 900",
      "unicode-range": range,
      src: `url("./${file}") format("woff2")`,
    })
  const face = (family: string, unicodeRange: string, status: string) => ({
    family: `"${family}"`,
    status,
    style: "normal",
    unicodeRange,
    weight: "100 900",
  })
  vi.stubGlobal("CSSFontFaceRule", FakeFontFaceRule)
  Object.defineProperty(document, "styleSheets", {
    configurable: true,
    value: [
      {
        get cssRules(): never {
          throw new Error("Another site's stylesheet")
        },
      },
      {
        cssRules: [
          rule("Brand Sans", "latin.woff2", "U+0-FF"),
          rule("Brand Sans", "greek.woff2", "U+370-3FF"),
          rule("Code Mono", "mono.woff2", "U+0-FF"),
        ],
      },
    ],
  })
  Object.defineProperty(document, "fonts", {
    configurable: true,
    value: [
      face("Brand Sans", "U+0-FF", "loaded"),
      face("Brand Sans", "U+370-3FF", "unloaded"),
      face("Code Mono", "U+0-FF", "loaded"),
    ],
  })
  document.documentElement.style.fontFamily = '"Brand Sans", sans-serif'

  expect(findAppFonts().map((font) => [font.family, font.url])).toEqual([
    ["Brand Sans", "https://app.example.com/assets/latin.woff2"],
  ])
})
