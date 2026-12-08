// apps/web/src/features/conversations/components/tools/brand/brand-kit-row.tsx

import type { ReactNode } from "react"
import { Link } from "@tanstack/react-router"
import { PaletteIcon } from "lucide-react"

import { ToolHeading } from "@/components/tool-ui/tool-heading"
import { ToolResultCard } from "@/components/tool-ui/result-card"
import { Badge } from "@/components/ui/badge"
import {
  FONT_ROLE_LABELS,
  LOGO_VARIANT_LABELS,
} from "@/features/brand-kits/components/brand-kit-form-model"
import { BrandSwatches } from "@/features/brand-kits/components/brand-swatches"
import {
  brandPalette,
  type PaletteGroup,
} from "@/features/conversations/components/tools/brand/brand-palette"
import type {
  BrandKitToolKit,
  BrandKitToolMode,
  BrandKitToolResult,
} from "@/features/conversations/native-tools/brand-kit-tools"
import { FileThumbnail } from "@/features/files/components/file-thumbnail"
import { titleCaseToken } from "@/lib/format"

// Font roles in a retained result aren't checked against the editor's set.
const fontRoleLabels: Record<string, string> = FONT_ROLE_LABELS

const NO_KIT_SUMMARIES: Record<BrandKitToolMode, string> = {
  kit: "No Brand Kit in use",
  ask: "No brand chosen yet, so the agent asks which to use",
  none: "No brand, as chosen for this conversation",
  unattended: "Several brands and none chosen, so the agent works without one",
  no_kits: "This workspace has no confirmed Brand Kits",
  unknown: "No Brand Kit in use",
}

export function BrandKitRow({
  defaultOpen,
  isUse,
  result,
}: {
  defaultOpen: boolean
  isUse: boolean
  result: BrandKitToolResult
}) {
  const { kit } = result
  const heading = isUse ? "Use Brand Kit" : "Read Brand Kit"
  const palette = kit ? brandPalette(kit.colours) : []
  const unique = palette.flatMap((group) => group.colours)
  return (
    <ToolResultCard
      ariaLabel={kit ? `${heading}: ${kit.name}` : heading}
      defaultOpen={defaultOpen}
      details={kit ? kitDetails(kit, isUse) : []}
      expandable={kit !== null || result.kits.length > 0}
      heading={<ToolHeading icon={PaletteIcon}>{heading}</ToolHeading>}
      summary={summaryText(result, isUse)}
      trailing={
        kit ? (
          <span className="flex items-center gap-2 pr-2">
            <BrandSwatches
              colours={unique.map((colour) => ({ hex: colour.hex, name: colour.name ?? "" }))}
              limit={6}
            />
            {kit.isMaster ? <Badge variant="outline">Master</Badge> : null}
          </span>
        ) : null
      }
    >
      {kit ? <KitSheet kit={kit} palette={palette} /> : <KitList kits={result.kits} />}
    </ToolResultCard>
  )
}

function summaryText(result: BrandKitToolResult, isUse: boolean) {
  if (result.kit) return isUse ? `${result.kit.name} from now on` : result.kit.name
  if (isUse) return "No brand from now on"
  return NO_KIT_SUMMARIES[result.mode]
}

function kitDetails(kit: BrandKitToolKit, isUse: boolean) {
  return [
    { label: "Brand Kit", value: kit.name },
    { label: "From", value: kit.isMaster ? "Master Brand Kit" : "This Workspace" },
    {
      label: "Applies To",
      value: isUse ? "This conversation, from now on" : "Work the agent does with this brand",
    },
  ]
}

function KitSheet({ kit, palette }: { kit: BrandKitToolKit; palette: PaletteGroup[] }) {
  const fontGroups = groupFonts(kit.fonts)
  const { voice, rules } = kit
  return (
    <div className="flex min-w-0 flex-col gap-4 text-sm">
      {palette.length > 0 ? <PaletteStrip palette={palette} /> : null}
      <dl className="grid min-w-0 grid-cols-[6.5rem_minmax(0,1fr)] gap-x-4 gap-y-2.5">
        {palette.map((group) => (
          <Row key={group.role} label={titleCaseToken(group.role, "Other")}>
            <ul className="flex flex-wrap gap-x-4 gap-y-1">
              {group.colours.map((colour) => (
                <li className="flex items-center gap-1.5" key={colour.hex}>
                  <span
                    aria-hidden
                    className="border-border size-3.5 shrink-0 rounded-full border"
                    style={{ backgroundColor: colour.hex }}
                  />
                  {colour.name ? <span>{colour.name}</span> : null}
                  <span className="text-muted-foreground text-xs tabular-nums">{colour.hex}</span>
                </li>
              ))}
            </ul>
          </Row>
        ))}
        {fontGroups.map(([role, fonts]) => (
          <Row key={role} label={fontRoleLabels[role] ?? titleCaseToken(role, "Other")}>
            <span className="flex flex-wrap gap-x-1">
              {fonts.map((font, index) => (
                <span key={`${font.family}-${String(index)}`}>
                  <span style={{ fontFamily: `"${font.family}", var(--font-sans)` }}>
                    {font.family}
                  </span>
                  {index < fonts.length - 1 ? "," : null}
                </span>
              ))}
            </span>
          </Row>
        ))}
        {voice.tone ? <Row label="Tone">{voice.tone}</Row> : null}
        {voice.use.length > 0 ? <Row label="Words To Use">{voice.use.join(", ")}</Row> : null}
        {voice.avoid.length > 0 ? <Row label="Words To Avoid">{voice.avoid.join(", ")}</Row> : null}
        {rules.do.length > 0 ? (
          <Row label="Do">
            <Lines items={rules.do} />
          </Row>
        ) : null}
        {rules.dont.length > 0 ? (
          <Row label="Don't">
            <Lines items={rules.dont} />
          </Row>
        ) : null}
        {kit.imagery ? <Row label="Imagery">{kit.imagery}</Row> : null}
        <Row label="Logos">
          {kit.logos.length > 0 ? (
            <ul className="flex flex-wrap gap-3">
              {kit.logos.map((logo, index) => (
                <li
                  className="flex w-20 min-w-0 flex-col items-center gap-1"
                  key={`${logo.fileId}-${String(index)}`}
                >
                  <FileThumbnail
                    file={{
                      id: logo.fileId,
                      category: "image",
                      name: logo.name,
                      processing_status: "ready",
                    }}
                  />
                  <span className="text-muted-foreground max-w-full truncate text-xs">
                    {LOGO_VARIANT_LABELS[logo.variant]}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <span className="text-muted-foreground">None yet, so the agent won't add a logo.</span>
          )}
        </Row>
      </dl>
      <Link
        className="text-link self-start text-xs underline-offset-4 hover:underline"
        search={{ tab: "brand-kits" }}
        to="/workspace-settings"
      >
        Open Brand Kits
      </Link>
    </div>
  )
}

// The kit's colours side by side, so the brand reads at a glance.
function PaletteStrip({ palette }: { palette: PaletteGroup[] }) {
  return (
    <div aria-hidden className="border-border flex h-10 overflow-hidden rounded-md border">
      {palette.flatMap((group) =>
        group.colours.map((colour) => (
          <span
            className="min-w-2 flex-1"
            key={colour.hex}
            style={{ backgroundColor: colour.hex }}
            title={colour.name ? `${colour.name} ${colour.hex}` : colour.hex}
          />
        ))
      )}
    </div>
  )
}

function Row({ children, label }: { children: ReactNode; label: string }) {
  return (
    <>
      <dt className="text-muted-foreground pt-px text-xs">{label}</dt>
      <dd className="min-w-0 wrap-break-word">{children}</dd>
    </>
  )
}

function Lines({ items }: { items: string[] }) {
  return (
    <ul className="flex flex-col gap-0.5">
      {items.map((item, index) => (
        <li key={`${item}-${String(index)}`}>{item}</li>
      ))}
    </ul>
  )
}

function groupFonts(fonts: BrandKitToolKit["fonts"]) {
  const groups = new Map<string, BrandKitToolKit["fonts"]>()
  for (const font of fonts) groups.set(font.role, [...(groups.get(font.role) ?? []), font])
  return [...groups.entries()]
}

function KitList({ kits }: { kits: BrandKitToolResult["kits"] }) {
  return (
    <ul aria-label="Brands to choose from" className="flex flex-col gap-1 text-sm">
      {kits.map((kit) => (
        <li className="flex items-center gap-2" key={kit.id}>
          <span className="truncate">{kit.name}</span>
          {kit.isMaster ? <Badge variant="outline">Master</Badge> : null}
        </li>
      ))}
    </ul>
  )
}
