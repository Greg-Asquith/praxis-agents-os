// apps/web/src/features/brand-kits/components/brand-kit-dialog.tsx

import { useMemo, useState, type ReactNode } from "react"
import { ChevronDownIcon, PlusIcon, Trash2Icon } from "lucide-react"

import { FormAlerts } from "@/components/forms/form-alerts"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import {
  COLOUR_ROLE_LABELS,
  FONT_ROLE_LABELS,
  LOGO_SHAPE_LABELS,
  LOGO_VARIANT_LABELS,
  MAX_BRAND_COLOURS,
  MAX_BRAND_FONTS,
  MAX_BRAND_LOGOS,
  buildBrandKitPayload,
  colourFieldId,
  editColour,
  fontFieldId,
  initialBrandKitFormState,
  nextKey,
  normaliseHex,
  unfilledGuideLogos,
  validateBrandKitFormState,
  type BrandKitFormState,
  type ColourDraft,
  type FontDraft,
  type LogoDraft,
} from "@/features/brand-kits/components/brand-kit-form-model"
import { LogoPicker } from "@/features/brand-kits/components/logo-picker"
import type {
  BrandGuideLogo,
  BrandKit,
  BrandKitPayload,
  BrandKitStatus,
} from "@/features/brand-kits/types"
import { FileThumbnail } from "@/features/files/components/file-thumbnail"
import { getErrorMessage } from "@/lib/api/errors"
import { pluralize } from "@/lib/format"
import { buildFieldErrors } from "@/lib/forms"

type BrandKitDialogProps = {
  kit: BrandKit | null
  // The master kit's logos are platform Files.
  master: boolean
  isPending: boolean
  onOpenChange: (open: boolean) => void
  onSubmit: (payload: BrandKitPayload) => Promise<BrandKit>
}

export function BrandKitDialog({
  kit,
  master,
  isPending,
  onOpenChange,
  onSubmit,
}: BrandKitDialogProps) {
  const [state, setState] = useState<BrandKitFormState>(() => initialBrandKitFormState(kit))
  const [formError, setFormError] = useState<string | null>(null)
  const [showValidation, setShowValidation] = useState(false)
  const validationEntries = useMemo(() => validateBrandKitFormState(state), [state])
  const visibleEntries = showValidation ? validationEntries : []
  const fieldErrors = buildFieldErrors(visibleEntries)
  const latestRevisions = useMemo(
    () => new Map((kit?.logos ?? []).map((logo) => [logo.revision_id, logo.is_latest])),
    [kit]
  )
  const confirmed = kit?.status === "confirmed"
  const guideSlots = unfilledGuideLogos(kit?.guide_logos ?? [], state.logos)
  // Opens Logos when the guide lists versions for the person to add.
  const [logosOpen] = useState(() => guideSlots.length > 0)

  function update(patch: Partial<BrandKitFormState>) {
    setState((current) => ({ ...current, ...patch }))
  }

  function updateColour(key: number, patch: Partial<ColourDraft>) {
    update({
      colours: state.colours.map((item) => (item.key === key ? editColour(item, patch) : item)),
    })
  }

  function updateFont(key: number, patch: Partial<FontDraft>) {
    update({ fonts: state.fonts.map((item) => (item.key === key ? { ...item, ...patch } : item)) })
  }

  function addLogo(
    file: { id: string; name: string },
    placement: Pick<LogoDraft, "variant" | "shape">
  ) {
    update({
      logos: [
        ...state.logos,
        {
          key: nextKey(state.logos),
          fileId: file.id,
          fileName: file.name,
          revisionId: null,
          ...placement,
        },
      ],
    })
  }

  function updateLogo(key: number, patch: Partial<LogoDraft>) {
    update({ logos: state.logos.map((item) => (item.key === key ? { ...item, ...patch } : item)) })
  }

  async function save(status: BrandKitStatus) {
    setFormError(null)
    setShowValidation(true)
    if (validationEntries.length > 0) return
    try {
      await onSubmit(buildBrandKitPayload(state, status))
      onOpenChange(false)
    } catch (error) {
      setFormError(getErrorMessage(error))
    }
  }

  return (
    <Dialog onOpenChange={onOpenChange} open>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>
            {master ? "Master Brand Kit" : kit ? "Edit Brand Kit" : "New Brand Kit"}
          </DialogTitle>
          <DialogDescription>
            {master
              ? "Your company's own brand. Every workspace can use it, and only super admins can change it."
              : "The colours, fonts, logos, and voice agents use when they make work for this brand."}
            {kit?.source_file && !confirmed
              ? ` Praxis read this draft from ${kit.source_file.name}. Check each value against the guide before you confirm it.`
              : null}
          </DialogDescription>
        </DialogHeader>

        <form
          className="flex min-w-0 flex-col gap-4"
          id="brand-kit-form"
          noValidate
          onSubmit={(event) => {
            event.preventDefault()
            void save(confirmed ? "confirmed" : "draft")
          }}
        >
          <FormAlerts
            error={formError}
            errorTitle="Brand Kit not saved"
            validationEntries={visibleEntries}
          />

          <Field data-invalid={fieldErrors["brand-kit-name"] ? true : undefined}>
            <FieldLabel htmlFor="brand-kit-name">Name</FieldLabel>
            <Input
              aria-invalid={fieldErrors["brand-kit-name"] ? true : undefined}
              id="brand-kit-name"
              maxLength={100}
              onChange={(event) => {
                update({ name: event.currentTarget.value })
              }}
              placeholder="Acme"
              value={state.name}
            />
            <FieldError>{fieldErrors["brand-kit-name"]}</FieldError>
          </Field>

          <Section
            action={
              <Button
                disabled={state.colours.length >= MAX_BRAND_COLOURS}
                onClick={() => {
                  update({
                    colours: [
                      ...state.colours,
                      {
                        key: nextKey(state.colours),
                        name: "",
                        hex: "#000000",
                        role: "accent",
                        estimated: false,
                      },
                    ],
                  })
                }}
                size="sm"
                type="button"
                variant="outline"
              >
                <PlusIcon data-icon="inline-start" />
                Add Colour
              </Button>
            }
            open
            summary={<Swatches colours={state.colours} />}
            title="Colours"
          >
            {state.colours.map((colour) => (
              <ColourRow
                colour={colour}
                error={fieldErrors[colourFieldId(colour.key)]}
                key={colour.key}
                onChange={(patch) => {
                  updateColour(colour.key, patch)
                }}
                onRemove={() => {
                  update({ colours: state.colours.filter((item) => item.key !== colour.key) })
                }}
              />
            ))}
          </Section>

          <Section
            action={
              <Button
                disabled={state.fonts.length >= MAX_BRAND_FONTS}
                onClick={() => {
                  update({
                    fonts: [
                      ...state.fonts,
                      {
                        key: nextKey(state.fonts),
                        family: "",
                        role: state.fonts.length === 0 ? "heading" : "body",
                        fallback: "",
                      },
                    ],
                  })
                }}
                size="sm"
                type="button"
                variant="outline"
              >
                <PlusIcon data-icon="inline-start" />
                Add Font
              </Button>
            }
            summary={state.fonts
              .map((font) => font.family)
              .filter(Boolean)
              .join(", ")}
            title="Fonts"
          >
            {state.fonts.map((font) => (
              <FontRow
                error={fieldErrors[fontFieldId(font.key)]}
                font={font}
                key={font.key}
                onChange={(patch) => {
                  updateFont(font.key, patch)
                }}
                onRemove={() => {
                  update({ fonts: state.fonts.filter((item) => item.key !== font.key) })
                }}
              />
            ))}
          </Section>

          <Section
            action={
              <LogoPicker
                disabled={state.logos.length >= MAX_BRAND_LOGOS}
                onPick={(file) => {
                  addLogo(file, {
                    variant: state.logos.length === 0 ? "primary" : "mark",
                    shape: "landscape",
                  })
                }}
                platform={master}
              />
            }
            open={logosOpen}
            summary={
              guideSlots.length > 0
                ? `${pluralCount(state.logos.length, "logo")}, ${String(guideSlots.length)} to add from the guide`
                : pluralCount(state.logos.length, "logo")
            }
            title="Logos"
          >
            {state.logos.map((logo) => (
              <LogoRow
                isLatest={
                  logo.revisionId === null || latestRevisions.get(logo.revisionId) !== false
                }
                key={logo.key}
                logo={logo}
                onChange={(patch) => {
                  updateLogo(logo.key, patch)
                }}
                onRemove={() => {
                  update({ logos: state.logos.filter((item) => item.key !== logo.key) })
                }}
              />
            ))}
            {guideSlots.map((slot, index) => (
              <GuideLogoSlot
                disabled={state.logos.length >= MAX_BRAND_LOGOS}
                key={`${slot.variant}-${slot.shape}-${String(index)}`}
                onPick={(file) => {
                  addLogo(file, { variant: slot.variant, shape: slot.shape })
                }}
                platform={master}
                slot={slot}
              />
            ))}
          </Section>

          <Section summary={state.tone.split("\n")[0] ?? ""} title="Voice">
            <TextField
              description="A sentence or two on how the brand sounds."
              id="brand-kit-tone"
              label="Tone"
              onChange={(tone) => {
                update({ tone })
              }}
              rows={2}
              value={state.tone}
            />
            <div className="grid gap-3 sm:grid-cols-2">
              <TextField
                description="One per line."
                id="brand-kit-use"
                label="Words and Phrases to Use"
                onChange={(use) => {
                  update({ use })
                }}
                value={state.use}
              />
              <TextField
                description="One per line."
                id="brand-kit-avoid"
                label="Words and Phrases to Avoid"
                onChange={(avoid) => {
                  update({ avoid })
                }}
                value={state.avoid}
              />
            </div>
          </Section>

          <Section
            summary={pluralCount(lineCount(state.do) + lineCount(state.dont), "rule")}
            title="Rules"
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <TextField
                description="One per line, such as clear space round the logo."
                id="brand-kit-do"
                label="Do"
                onChange={(value) => {
                  update({ do: value })
                }}
                value={state.do}
              />
              <TextField
                description="One per line, such as colours never to put together."
                id="brand-kit-dont"
                label="Don't"
                onChange={(dont) => {
                  update({ dont })
                }}
                value={state.dont}
              />
            </div>
          </Section>

          <Section summary={state.imagery.split("\n")[0] ?? ""} title="Imagery">
            <TextField
              description="The style of photos and illustrations the brand uses."
              id="brand-kit-imagery"
              label="Photo and Illustration Style"
              onChange={(imagery) => {
                update({ imagery })
              }}
              rows={3}
              value={state.imagery}
            />
          </Section>
        </form>

        <DialogFooter className="items-center">
          {!confirmed ? (
            <p className="text-muted-foreground mr-auto text-xs">
              Agents use a kit only after you confirm it.
            </p>
          ) : null}
          <Button
            disabled={isPending}
            onClick={() => {
              onOpenChange(false)
            }}
            type="button"
            variant="outline"
          >
            Cancel
          </Button>
          {confirmed ? (
            <Button disabled={isPending} form="brand-kit-form" type="submit">
              {isPending ? "Saving" : "Save Changes"}
            </Button>
          ) : (
            <>
              <Button disabled={isPending} form="brand-kit-form" type="submit" variant="outline">
                Save Draft
              </Button>
              <Button
                disabled={isPending}
                onClick={() => {
                  void save("confirmed")
                }}
                type="button"
              >
                {isPending ? "Saving" : "Confirm Kit"}
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Section({
  action,
  children,
  open = false,
  summary,
  title,
}: {
  action?: ReactNode
  children: ReactNode
  open?: boolean
  summary: ReactNode
  title: string
}) {
  return (
    <details className="group rounded-md border" open={open}>
      <summary className="focus-visible:ring-ring flex cursor-pointer list-none items-center gap-3 rounded-md px-4 py-3 text-sm outline-none focus-visible:ring-2 [&::-webkit-details-marker]:hidden">
        <span className="font-medium">{title}</span>
        <span className="text-muted-foreground min-w-0 flex-1 truncate">{summary}</span>
        <ChevronDownIcon
          aria-hidden="true"
          className="text-muted-foreground size-4 shrink-0 transition-transform group-open:rotate-180"
        />
      </summary>
      <div className="flex flex-col gap-3 border-t p-4">
        {action ? <div className="flex justify-end">{action}</div> : null}
        {children}
      </div>
    </details>
  )
}

export function Swatches({ colours }: { colours: readonly { hex: string; name: string }[] }) {
  if (colours.length === 0) return <span>No colours yet</span>
  return (
    <span className="flex items-center gap-1">
      {colours.map((colour, index) => (
        <span
          className="size-4 shrink-0 rounded-sm border"
          key={`${colour.hex}-${String(index)}`}
          style={{ backgroundColor: normaliseHex(colour.hex) ?? "transparent" }}
          title={`${colour.name} ${colour.hex}`}
        />
      ))}
    </span>
  )
}

function ColourRow({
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

function FontRow({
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

function LogoRow({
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

function GuideLogoSlot({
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

function TextField({
  description,
  id,
  label,
  onChange,
  rows = 4,
  value,
}: {
  description: string
  id: string
  label: string
  onChange: (value: string) => void
  rows?: number
  value: string
}) {
  return (
    <Field>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <Textarea
        id={id}
        onChange={(event) => {
          onChange(event.currentTarget.value)
        }}
        rows={rows}
        value={value}
      />
      <FieldDescription>{description}</FieldDescription>
    </Field>
  )
}

function lineCount(value: string) {
  return value.split("\n").filter((line) => line.trim()).length
}

function pluralCount(count: number, noun: string) {
  return count === 0 ? `No ${noun}s yet` : `${String(count)} ${pluralize(count, noun)}`
}
