// apps/web/src/features/brand-kits/components/brand-kit-rows.tsx

import { Trash2Icon } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { FieldError } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  COLOUR_ROLE_LABELS,
  FONT_ROLE_LABELS,
  LOGO_SHAPE_LABELS,
  LOGO_VARIANT_LABELS,
  colourFieldId,
  fontFieldId,
  normaliseHex,
  type ColourDraft,
  type FontDraft,
  type LogoDraft,
} from "@/features/brand-kits/components/brand-kit-form-model"
import { LogoPicker } from "@/features/brand-kits/components/logo-picker"
import type { BrandGuideLogo } from "@/features/brand-kits/types"
import { FileThumbnail } from "@/features/files/components/file-thumbnail"

export function ColourRow({
  colour,
  error,
  onChange,
  onRemove,
}: {
  colour: ColourDraft
  error: string | undefined
  onChange: (patch: Partial<ColourDraft>) => void
  onRemove: () => void
}) {
  const id = colourFieldId(colour.key)
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-2">
        <input
          aria-label="Pick Colour"
          className="size-8 shrink-0 cursor-pointer rounded-md border bg-transparent p-0.5"
          onChange={(event) => {
            onChange({ hex: event.currentTarget.value.toUpperCase() })
          }}
          type="color"
          value={normaliseHex(colour.hex) ?? "#000000"}
        />
        <Input
          aria-invalid={error ? true : undefined}
          aria-label="Colour Name"
          className="min-w-32 flex-1"
          id={id}
          maxLength={60}
          onChange={(event) => {
            onChange({ name: event.currentTarget.value })
          }}
          placeholder="Ocean Blue"
          value={colour.name}
        />
        <Input
          aria-invalid={error ? true : undefined}
          aria-label="Hex Value"
          className="w-28 font-mono"
          maxLength={7}
          onChange={(event) => {
            onChange({ hex: event.currentTarget.value })
          }}
          value={colour.hex}
        />
        {colour.estimated ? (
          <Badge title="Read from a swatch in the brand guide. Check it." variant="warning">
            Estimated
          </Badge>
        ) : null}
        <LabelSelect
          ariaLabel="Colour Role"
          labels={COLOUR_ROLE_LABELS}
          onChange={(role) => {
            onChange({ role })
          }}
          value={colour.role}
        />
        <RemoveButton label="Remove Colour" onRemove={onRemove} />
      </div>
      {error ? <FieldError>{error}</FieldError> : null}
    </div>
  )
}

export function FontRow({
  error,
  font,
  onChange,
  onRemove,
}: {
  error: string | undefined
  font: FontDraft
  onChange: (patch: Partial<FontDraft>) => void
  onRemove: () => void
}) {
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-2">
        <Input
          aria-invalid={error ? true : undefined}
          aria-label="Font"
          className="min-w-36 flex-1"
          id={fontFieldId(font.key)}
          maxLength={80}
          onChange={(event) => {
            onChange({ family: event.currentTarget.value })
          }}
          placeholder="Brand Sans"
          value={font.family}
        />
        <LabelSelect
          ariaLabel="Font Role"
          labels={FONT_ROLE_LABELS}
          onChange={(role) => {
            onChange({ role })
          }}
          value={font.role}
        />
        <Input
          aria-label="Fallback Font"
          className="min-w-32 flex-1"
          maxLength={80}
          onChange={(event) => {
            onChange({ fallback: event.currentTarget.value })
          }}
          placeholder="Fallback, such as Arial"
          value={font.fallback}
        />
        <RemoveButton label="Remove Font" onRemove={onRemove} />
      </div>
      {error ? <FieldError>{error}</FieldError> : null}
    </div>
  )
}

export function LogoRow({
  isLatest,
  logo,
  onChange,
  onRemove,
}: {
  isLatest: boolean
  logo: LogoDraft
  onChange: (patch: Partial<LogoDraft>) => void
  onRemove: () => void
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <FileThumbnail
        file={{ id: logo.fileId, category: "image", processing_status: "ready" }}
        size="sm"
      />
      <span className="flex min-w-32 flex-1 flex-col gap-0.5">
        <span className="truncate text-sm">{logo.fileName}</span>
        {!isLatest ? (
          <span className="flex items-center gap-2">
            <Badge variant="warning">Newer Version in Files</Badge>
            <Button
              onClick={() => {
                onChange({ revisionId: null })
              }}
              size="xs"
              type="button"
              variant="link"
            >
              Use Latest
            </Button>
          </span>
        ) : null}
      </span>
      <LabelSelect
        ariaLabel="Logo Variant"
        labels={LOGO_VARIANT_LABELS}
        onChange={(variant) => {
          onChange({ variant })
        }}
        value={logo.variant}
      />
      <LabelSelect
        ariaLabel="Logo Shape"
        labels={LOGO_SHAPE_LABELS}
        onChange={(shape) => {
          onChange({ shape })
        }}
        value={logo.shape}
      />
      <RemoveButton label="Remove Logo" onRemove={onRemove} />
    </div>
  )
}

export function GuideLogoSlot({
  disabled,
  onPick,
  platform,
  slot,
}: {
  disabled: boolean
  onPick: (file: { id: string; name: string }) => void
  platform: boolean
  slot: BrandGuideLogo
}) {
  const details = [slot.description, slot.page ? `page ${String(slot.page)}` : ""]
    .filter(Boolean)
    .join(", ")
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-md border border-dashed p-2">
      <span className="flex min-w-32 flex-1 flex-col gap-0.5">
        <span className="text-sm">
          {LOGO_VARIANT_LABELS[slot.variant]}, {LOGO_SHAPE_LABELS[slot.shape]}
        </span>
        <span className="text-muted-foreground truncate text-xs">
          In the guide{details ? `: ${details}` : ""}
        </span>
      </span>
      <LogoPicker disabled={disabled} onPick={onPick} platform={platform} />
    </div>
  )
}

function LabelSelect<Value extends string>({
  ariaLabel,
  labels,
  onChange,
  value,
}: {
  ariaLabel: string
  labels: Record<Value, string>
  onChange: (value: Value) => void
  value: Value
}) {
  const entries = Object.entries(labels) as [Value, string][]
  return (
    <Select
      onValueChange={(next) => {
        if (next) onChange(next)
      }}
      value={value}
    >
      <SelectTrigger aria-label={ariaLabel} className="w-auto min-w-28">
        <SelectValue />
      </SelectTrigger>
      <SelectContent align="start">
        {entries.map(([option, label]) => (
          <SelectItem key={option} label={label} value={option}>
            {label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

function RemoveButton({ label, onRemove }: { label: string; onRemove: () => void }) {
  return (
    <Button aria-label={label} onClick={onRemove} size="icon-sm" type="button" variant="ghost">
      <Trash2Icon />
    </Button>
  )
}
