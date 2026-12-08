// apps/web/src/features/conversations/native-tools/brand-kit-tools.ts

import type { BrandLogoShape, BrandLogoVariant } from "@/features/brand-kits/types"
import { isRecord } from "@/lib/guards"

export const GET_BRAND_KIT_TOOL_NAME = "get_brand_kit"
export const USE_BRAND_KIT_TOOL_NAME = "use_brand_kit"

const LOGO_VARIANTS: readonly string[] = ["primary", "mark", "on_dark", "on_light"]
const LOGO_SHAPES: readonly string[] = ["square", "landscape"]

export type BrandKitToolKit = {
  id: string
  name: string
  isMaster: boolean
  colours: { name: string; hex: string; role: string }[]
  fonts: { family: string; role: string; fallback: string | null }[]
  logos: { fileId: string; name: string; variant: BrandLogoVariant; shape: BrandLogoShape }[]
  voice: { tone: string; use: string[]; avoid: string[] }
  rules: { do: string[]; dont: string[] }
  imagery: string
}

export type BrandKitToolResult = {
  kit: BrandKitToolKit | null
  // Only get_brand_kit lists the other kits.
  kits: { id: string; name: string; isMaster: boolean }[]
}

function unwrap(value: unknown): unknown {
  return isRecord(value) && isRecord(value["return_value"]) ? value["return_value"] : value
}

function mapAll<T extends object>(value: unknown, parse: (item: unknown) => T | null): T[] | null {
  if (!Array.isArray(value)) return null
  const items: T[] = []
  for (const raw of value) {
    const item = parse(raw)
    if (!item) return null
    items.push(item)
  }
  return items
}

function strings(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string" && item.trim() !== "")
    : []
}

function parseColour(value: unknown) {
  if (!isRecord(value)) return null
  const { name, hex, role } = value
  if (typeof name !== "string" || typeof hex !== "string" || !/^#[0-9a-f]{3,8}$/i.test(hex)) {
    return null
  }
  return { name, hex, role: typeof role === "string" ? role : "" }
}

function parseFont(value: unknown) {
  if (!isRecord(value) || typeof value["family"] !== "string") return null
  const { family, role, fallback } = value
  return {
    family,
    role: typeof role === "string" ? role : "",
    fallback: typeof fallback === "string" ? fallback : null,
  }
}

function parseLogo(value: unknown) {
  if (!isRecord(value)) return null
  const { file_id: fileId, name, variant, shape } = value
  if (
    typeof fileId !== "string" ||
    typeof name !== "string" ||
    typeof variant !== "string" ||
    !LOGO_VARIANTS.includes(variant) ||
    typeof shape !== "string" ||
    !LOGO_SHAPES.includes(shape)
  ) {
    return null
  }
  // The checks above narrow to the closed sets.
  return { fileId, name, variant: variant as BrandLogoVariant, shape: shape as BrandLogoShape }
}

function parseKitSummary(value: unknown) {
  if (!isRecord(value) || typeof value["id"] !== "string" || typeof value["name"] !== "string") {
    return null
  }
  return { id: value["id"], name: value["name"], isMaster: value["is_master"] === true }
}

function parseKit(value: unknown): BrandKitToolKit | null {
  const summary = parseKitSummary(value)
  if (!summary || !isRecord(value)) return null
  const colours = mapAll(value["colours"], parseColour)
  const fonts = mapAll(value["fonts"], parseFont)
  const logos = mapAll(value["logos"], parseLogo)
  if (!colours || !fonts || !logos) return null
  const voice = isRecord(value["voice"]) ? value["voice"] : {}
  const rules = isRecord(value["rules"]) ? value["rules"] : {}
  const imagery = typeof value["imagery"] === "string" ? value["imagery"] : ""
  return {
    ...summary,
    colours,
    fonts,
    logos,
    voice: {
      tone: typeof voice["tone"] === "string" ? voice["tone"] : "",
      use: strings(voice["use"]),
      avoid: strings(voice["avoid"]),
    },
    rules: { do: strings(rules["do"]), dont: strings(rules["dont"]) },
    imagery,
  }
}

export function brandKitToolResult(value: unknown): BrandKitToolResult | null {
  const result = unwrap(value)
  if (!isRecord(result) || !("kit" in result)) return null
  const rawKit = result["kit"]
  const kit = rawKit === null ? null : parseKit(rawKit)
  if (rawKit !== null && !kit) return null
  const kits = result["kits"] === undefined ? [] : mapAll(result["kits"], parseKitSummary)
  return kits ? { kit, kits } : null
}
