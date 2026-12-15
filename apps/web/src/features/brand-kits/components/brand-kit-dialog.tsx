// apps/web/src/features/brand-kits/components/brand-kit-dialog.tsx

import { appConfig } from "@/config/app"
import { useState, type ReactNode } from "react"
import { ChevronDownIcon, PlusIcon } from "lucide-react"

import { FormAlerts } from "@/components/forms/form-alerts"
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
import { Textarea } from "@/components/ui/textarea"
import {
  MAX_BRAND_COLOURS,
  MAX_BRAND_FONTS,
  MAX_BRAND_LOGOS,
  addColour,
  addFont,
  addLogo,
  buildBrandKitPayload,
  colourFieldId,
  fontFieldId,
  initialBrandKitFormState,
  lines,
  patchColour,
  patchFont,
  patchLogo,
  removeColour,
  removeFont,
  removeLogo,
  unfilledGuideLogos,
  validateBrandKitFormState,
  type BrandKitFormState,
} from "@/features/brand-kits/components/brand-kit-form-model"
import {
  ColourRow,
  FontRow,
  GuideLogoSlot,
  LogoRow,
} from "@/features/brand-kits/components/brand-kit-rows"
import { BrandSwatchRow } from "@/features/brand-kits/components/brand-swatches"
import { LogoPicker } from "@/features/brand-kits/components/logo-picker"
import type { BrandKit, BrandKitPayload, BrandKitStatus } from "@/features/brand-kits/types"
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
  const [submittedStatus, setSubmittedStatus] = useState<BrandKitStatus | null>(null)
  const validationEntries = validateBrandKitFormState(state)
  const visibleEntries = showValidation ? validationEntries : []
  const fieldErrors = buildFieldErrors(visibleEntries)
  const latestRevisions = new Map(
    (kit?.logos ?? []).map((logo) => [logo.revision_id, logo.is_latest])
  )
  const confirmed = kit?.status === "confirmed"
  const guideSlots = unfilledGuideLogos(kit?.guide_logos ?? [], state.logos)
  // Set once on mount, so adding the guide's last logo doesn't close Logos.
  const [logosOpen] = useState(() => guideSlots.length > 0)
  const savingStatus = isPending ? submittedStatus : null

  function update(patch: Partial<BrandKitFormState>) {
    setState((current) => ({ ...current, ...patch }))
  }

  async function save(status: BrandKitStatus) {
    setFormError(null)
    setShowValidation(true)
    if (validationEntries.length > 0) return
    setSubmittedStatus(status)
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
            {kit?.source_file && !confirmed && kit.extraction_status !== "failed"
              ? ` ${appConfig.shortName} read this draft from ${kit.source_file.name}. Check each value against the guide before you confirm it.`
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
                  setState(addColour)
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
            summary={<BrandSwatchRow colours={state.colours} />}
            title="Colours"
          >
            {state.colours.map((colour) => (
              <ColourRow
                colour={colour}
                error={fieldErrors[colourFieldId(colour.key)]}
                key={colour.key}
                onChange={(patch) => {
                  setState((current) => patchColour(current, colour.key, patch))
                }}
                onRemove={() => {
                  setState((current) => removeColour(current, colour.key))
                }}
              />
            ))}
          </Section>

          <Section
            action={
              <Button
                disabled={state.fonts.length >= MAX_BRAND_FONTS}
                onClick={() => {
                  setState(addFont)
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
                  setState((current) => patchFont(current, font.key, patch))
                }}
                onRemove={() => {
                  setState((current) => removeFont(current, font.key))
                }}
              />
            ))}
          </Section>

          <Section
            action={
              <LogoPicker
                disabled={state.logos.length >= MAX_BRAND_LOGOS}
                onPick={(file) => {
                  setState((current) => addLogo(current, file))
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
                  setState((current) => patchLogo(current, logo.key, patch))
                }}
                onRemove={() => {
                  setState((current) => removeLogo(current, logo.key))
                }}
              />
            ))}
            {guideSlots.map((slot, index) => (
              <GuideLogoSlot
                disabled={state.logos.length >= MAX_BRAND_LOGOS}
                key={`${slot.variant}-${slot.shape}-${String(index)}`}
                onPick={(file) => {
                  setState((current) =>
                    addLogo(current, file, { variant: slot.variant, shape: slot.shape })
                  )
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
            summary={pluralCount(lines(state.do).length + lines(state.dont).length, "rule")}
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
                {savingStatus === "draft" ? "Saving" : "Save Draft"}
              </Button>
              <Button
                disabled={isPending}
                onClick={() => {
                  void save("confirmed")
                }}
                type="button"
              >
                {savingStatus === "confirmed" ? "Saving" : "Confirm Kit"}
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

function pluralCount(count: number, noun: string) {
  return count === 0 ? `No ${noun}s yet` : `${String(count)} ${pluralize(count, noun)}`
}
