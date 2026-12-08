// apps/web/src/features/conversations/components/tools/brand/brand-palette.ts

const ROLE_ORDER = ["primary", "secondary", "accent", "background", "text"]
// Guide reading names colours it can't name like "Secondary colour 2 (unnamed)".
const UNNAMED = /\bunnamed\b/i

export type PaletteColour = { hex: string; name: string | null }
export type PaletteGroup = { role: string; colours: PaletteColour[] }

function rank(role: string) {
  const index = ROLE_ORDER.indexOf(role)
  return index === -1 ? ROLE_ORDER.length : index
}

// One entry per hex, under its most important role, keeping the first real name.
export function brandPalette(colours: { hex: string; name: string; role: string }[]) {
  const sorted = [...colours].sort((a, b) => rank(a.role) - rank(b.role))
  const byHex = new Map<string, PaletteColour & { role: string }>()
  for (const colour of sorted) {
    const hex = colour.hex.toUpperCase()
    const name = colour.name.trim() === "" || UNNAMED.test(colour.name) ? null : colour.name
    const seen = byHex.get(hex)
    if (!seen) byHex.set(hex, { hex, name, role: colour.role })
    else seen.name ??= name
  }
  const groups: PaletteGroup[] = []
  for (const { role, hex, name } of byHex.values()) {
    const group = groups.find((item) => item.role === role)
    if (group) group.colours.push({ hex, name })
    else groups.push({ role, colours: [{ hex, name }] })
  }
  return groups
}
