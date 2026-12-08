// apps/web/src/features/brand-kits/components/brand-kit-form-model.ts

import type {
  BrandColourRole,
  BrandFontRole,
  BrandGuideLogo,
  BrandKit,
  BrandKitPayload,
  BrandKitStatus,
  BrandLogoShape,
  BrandLogoVariant,
} from "@/features/brand-kits/types"
import type { FormValidationEntry } from "@/lib/forms"

export const MAX_BRAND_COLOURS = 16
export const MAX_BRAND_FONTS = 6
export const MAX_BRAND_LOGOS = 12

const HEX_PATTERN = /^#?([0-9a-f]{6})$/i
const SHORT_HEX_PATTERN = /^#?([0-9a-f])([0-9a-f])([0-9a-f])$/i

export const COLOUR_ROLE_LABELS: Record<BrandColourRole, string> = {
  primary: "Primary",
  secondary: "Secondary",
  accent: "Accent",
  background: "Background",
  text: "Text",
}
export const FONT_ROLE_LABELS: Record<BrandFontRole, string> = {
  heading: "Headings",
  body: "Body",
}
export const LOGO_VARIANT_LABELS: Record<BrandLogoVariant, string> = {
  primary: "Primary",
  mark: "Mark Only",
  on_dark: "For Dark Backgrounds",
  on_light: "For Light Backgrounds",
}
export const LOGO_SHAPE_LABELS: Record<BrandLogoShape, string> = {
  square: "Square",
  landscape: "Landscape",
}

export type ColourDraft = {
  key: number
  name: string
  hex: string
  role: BrandColourRole
  // Read from a swatch in the brand guide; cleared once a person changes the value.
  estimated: boolean
}
export type FontDraft = { key: number; family: string; role: BrandFontRole; fallback: string }
export type LogoDraft = {
  key: number
  fileId: string
  fileName: string
  // Null uses the File's latest version when the kit is saved.
  revisionId: string | null
  variant: BrandLogoVariant
  shape: BrandLogoShape
}

export type BrandKitFormState = {
  name: string
  colours: ColourDraft[]
  fonts: FontDraft[]
  logos: LogoDraft[]
  tone: string
  use: string
  avoid: string
  do: string
  dont: string
  imagery: string
  // The brand guide the kit was read from. The editor keeps it as it is.
  sourceFileId: string | null
}

export function initialBrandKitFormState(kit: BrandKit | null): BrandKitFormState {
  return {
    name: kit?.name ?? "",
    colours: (kit?.colours ?? []).map((colour, key) => ({ key, ...colour })),
    fonts: (kit?.fonts ?? []).map((font, key) => ({
      key,
      family: font.family,
      role: font.role,
      fallback: font.fallback ?? "",
    })),
    logos: (kit?.logos ?? []).map((logo, key) => ({
      key,
      fileId: logo.file_id,
      fileName: logo.file_name,
      revisionId: logo.revision_id,
      variant: logo.variant,
      shape: logo.shape,
    })),
    tone: kit?.voice.tone ?? "",
    use: (kit?.voice.use ?? []).join("\n"),
    avoid: (kit?.voice.avoid ?? []).join("\n"),
    do: (kit?.rules.do ?? []).join("\n"),
    dont: (kit?.rules.dont ?? []).join("\n"),
    imagery: kit?.imagery ?? "",
    sourceFileId: kit?.source_file?.id ?? null,
  }
}

function nextKey(items: readonly { key: number }[]) {
  return Math.max(-1, ...items.map((item) => item.key)) + 1
}

/** Returns the colour as `#RRGGBB`, or null when it isn't a hex colour. */
export function normaliseHex(value: string): string | null {
  const trimmed = value.trim()
  const short = SHORT_HEX_PATTERN.exec(trimmed)
  if (short) {
    return `#${short
      .slice(1, 4)
      .map((digit) => `${digit}${digit}`)
      .join("")}`.toUpperCase()
  }
  const full = HEX_PATTERN.exec(trimmed)
  return full ? `#${full[1] ?? ""}`.toUpperCase() : null
}

/** Applies an edit to a colour; a new value replaces an estimated one, so the flag clears. */
export function editColour(colour: ColourDraft, patch: Partial<ColourDraft>): ColourDraft {
  const next = { ...colour, ...patch }
  return patch.hex !== undefined && patch.hex !== colour.hex ? { ...next, estimated: false } : next
}

export function addColour(state: BrandKitFormState): BrandKitFormState {
  const colour: ColourDraft = {
    key: nextKey(state.colours),
    name: "",
    hex: "#000000",
    role: "accent",
    estimated: false,
  }
  return { ...state, colours: [...state.colours, colour] }
}

export function patchColour(
  state: BrandKitFormState,
  key: number,
  patch: Partial<ColourDraft>
): BrandKitFormState {
  return {
    ...state,
    colours: state.colours.map((item) => (item.key === key ? editColour(item, patch) : item)),
  }
}

export function removeColour(state: BrandKitFormState, key: number): BrandKitFormState {
  return { ...state, colours: state.colours.filter((item) => item.key !== key) }
}

export function addFont(state: BrandKitFormState): BrandKitFormState {
  const font: FontDraft = {
    key: nextKey(state.fonts),
    family: "",
    role: state.fonts.length === 0 ? "heading" : "body",
    fallback: "",
  }
  return { ...state, fonts: [...state.fonts, font] }
}

export function patchFont(
  state: BrandKitFormState,
  key: number,
  patch: Partial<FontDraft>
): BrandKitFormState {
  return {
    ...state,
    fonts: state.fonts.map((item) => (item.key === key ? { ...item, ...patch } : item)),
  }
}

export function removeFont(state: BrandKitFormState, key: number): BrandKitFormState {
  return { ...state, fonts: state.fonts.filter((item) => item.key !== key) }
}

/** Adds a logo. Without a placement, the first logo is the primary and later ones are marks. */
export function addLogo(
  state: BrandKitFormState,
  file: { id: string; name: string },
  placement?: Pick<LogoDraft, "variant" | "shape">
): BrandKitFormState {
  const logo: LogoDraft = {
    key: nextKey(state.logos),
    fileId: file.id,
    fileName: file.name,
    revisionId: null,
    variant: state.logos.length === 0 ? "primary" : "mark",
    shape: "landscape",
    ...placement,
  }
  return { ...state, logos: [...state.logos, logo] }
}

export function patchLogo(
  state: BrandKitFormState,
  key: number,
  patch: Partial<LogoDraft>
): BrandKitFormState {
  return {
    ...state,
    logos: state.logos.map((item) => (item.key === key ? { ...item, ...patch } : item)),
  }
}

export function removeLogo(state: BrandKitFormState, key: number): BrandKitFormState {
  return { ...state, logos: state.logos.filter((item) => item.key !== key) }
}

/** The logo versions the brand guide shows that the kit has no logo for yet. */
export function unfilledGuideLogos(
  guideLogos: readonly BrandGuideLogo[],
  logos: readonly Pick<LogoDraft, "variant" | "shape">[]
): BrandGuideLogo[] {
  return guideLogos.filter(
    (slot) => !logos.some((logo) => logo.variant === slot.variant && logo.shape === slot.shape)
  )
}

export function colourFieldId(key: number) {
  return `brand-colour-${String(key)}`
}

export function fontFieldId(key: number) {
  return `brand-font-${String(key)}`
}

export function validateBrandKitFormState(state: BrandKitFormState): FormValidationEntry[] {
  const entries: FormValidationEntry[] = []
  if (!state.name.trim()) {
    entries.push({ fieldId: "brand-kit-name", label: "Name", message: "Enter the brand's name." })
  }
  for (const [index, colour] of state.colours.entries()) {
    const label = `Colour ${String(index + 1)}`
    if (!colour.name.trim()) {
      entries.push({ fieldId: colourFieldId(colour.key), label, message: "Name the colour." })
    } else if (normaliseHex(colour.hex) === null) {
      entries.push({
        fieldId: colourFieldId(colour.key),
        label,
        message: "Enter a hex colour, such as #1A2B3C.",
      })
    }
  }
  for (const [index, font] of state.fonts.entries()) {
    if (!font.family.trim()) {
      entries.push({
        fieldId: fontFieldId(font.key),
        label: `Font ${String(index + 1)}`,
        message: "Enter the font's name.",
      })
    }
  }
  return entries
}

export function lines(value: string) {
  return value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
}

export function buildBrandKitPayload(
  state: BrandKitFormState,
  status: BrandKitStatus
): BrandKitPayload {
  return {
    name: state.name.trim(),
    status,
    colours: state.colours.map((colour) => ({
      name: colour.name.trim(),
      hex: normaliseHex(colour.hex) ?? colour.hex,
      role: colour.role,
      estimated: colour.estimated,
    })),
    fonts: state.fonts.map((font) => ({
      family: font.family.trim(),
      role: font.role,
      fallback: font.fallback.trim() || null,
    })),
    voice: { tone: state.tone.trim(), use: lines(state.use), avoid: lines(state.avoid) },
    rules: { do: lines(state.do), dont: lines(state.dont) },
    imagery: state.imagery.trim(),
    logos: state.logos.map((logo) => ({
      file_id: logo.fileId,
      ...(logo.revisionId ? { revision_id: logo.revisionId } : {}),
      variant: logo.variant,
      shape: logo.shape,
    })),
    source_file_id: state.sourceFileId,
  }
}
