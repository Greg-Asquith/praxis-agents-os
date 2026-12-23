// apps/web/src/lib/app-fonts.ts

export type AppFont = { url: string; family: string; weight: string; style: string; range: string }

const files = new Map<string, Promise<ArrayBuffer | null>>()

function plain(value: string) {
  return value.replace(/["'\s]/g, "").toLowerCase()
}

function fontFaceRules() {
  return [...document.styleSheets].flatMap((sheet) => {
    try {
      return [...sheet.cssRules].filter((rule) => rule instanceof CSSFontFaceRule)
    } catch {
      // The browser hides the rules of a stylesheet from another site.
      return []
    }
  })
}

// The files of the app's main font that the browser has loaded, one for each weight and range of
// characters in use. The rest stay unloaded, since a font can have dozens.
export function findAppFonts(): AppFont[] {
  const main = plain(getComputedStyle(document.documentElement).fontFamily.split(",")[0] ?? "")
  const loaded = new Set(
    [...document.fonts]
      .filter((face) => face.status === "loaded" && plain(face.family) === main)
      .map((face) => [face.weight, face.style, face.unicodeRange].map(plain).join())
  )
  return fontFaceRules().flatMap((rule) => {
    const read = (name: string, initial = "") => rule.style.getPropertyValue(name) || initial
    const font = {
      family: read("font-family").replace(/["']/g, ""),
      weight: read("font-weight", "normal"),
      style: read("font-style", "normal"),
      range: read("unicode-range", "U+0-10FFFF"),
    }
    const source = /url\(["']?([^"')]+)/.exec(read("src"))?.[1]
    if (
      !source ||
      plain(font.family) !== main ||
      !loaded.has([font.weight, font.style, font.range].map(plain).join())
    ) {
      return []
    }
    return [{ ...font, url: new URL(source, rule.parentStyleSheet?.href ?? document.baseURI).href }]
  })
}

// One download for the whole app, which the browser usually has saved already.
export function readFontFile(url: string) {
  const saved = files.get(url)
  if (saved) {
    return saved
  }
  const file = fetch(url)
    .then((response) => (response.ok ? response.arrayBuffer() : null))
    .catch(() => null)
  files.set(url, file)
  return file
}
