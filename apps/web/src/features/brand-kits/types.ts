// apps/web/src/features/brand-kits/types.ts

export type BrandKitStatus = "draft" | "confirmed"
export type BrandColourRole = "primary" | "secondary" | "accent" | "background" | "text"
export type BrandFontRole = "heading" | "body"
export type BrandLogoVariant = "primary" | "mark" | "on_dark" | "on_light"
export type BrandLogoShape = "square" | "landscape"

type BrandColour = { name: string; hex: string; role: BrandColourRole }
type BrandFont = { family: string; role: BrandFontRole; fallback: string | null }
type BrandVoice = { tone: string; use: string[]; avoid: string[] }
type BrandRules = { do: string[]; dont: string[] }

type BrandKitLogo = {
  id: string
  file_id: string
  revision_id: string
  file_name: string
  variant: BrandLogoVariant
  shape: BrandLogoShape
  // False when the File has a newer version than the one the kit uses.
  is_latest: boolean
}

export type BrandKit = {
  id: string
  scope: "workspace" | "platform"
  name: string
  status: BrandKitStatus
  colours: BrandColour[]
  fonts: BrandFont[]
  voice: BrandVoice
  rules: BrandRules
  imagery: string
  logos: BrandKitLogo[]
  source_file: { id: string; name: string } | null
  can_edit: boolean
  created_at: string
  updated_at: string
}

export type BrandKitListResponse = { master: BrandKit | null; kits: BrandKit[] }

type BrandKitLogoInput = {
  file_id: string
  // Omit to use the File's latest version.
  revision_id?: string
  variant: BrandLogoVariant
  shape: BrandLogoShape
}

export type BrandKitPayload = {
  name: string
  status: BrandKitStatus
  colours: BrandColour[]
  fonts: BrandFont[]
  voice: BrandVoice
  rules: BrandRules
  imagery: string
  logos: BrandKitLogoInput[]
  source_file_id: string | null
}
