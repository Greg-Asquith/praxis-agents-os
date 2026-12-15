// apps/web/src/integrations/meta_ads/components/link-and-button.tsx

import { ButtonSelect } from "@/integrations/meta_ads/components/button-select"
import { LabelledInput } from "@/integrations/meta_ads/components/editor-fields"
import type { AdCheck } from "@/integrations/meta_ads/lib/create-ads-checks"
import { blankToNull, type SharedKey } from "@/integrations/meta_ads/lib/create-ads-edits"

/** A website link and button, for one ad or for every ad that shares them. */
export function LinkAndButton({
  allowedButtons,
  buttonChecks,
  callToAction,
  disabled,
  hint,
  id,
  link,
  linkChecks,
  onChange,
}: {
  allowedButtons: readonly string[]
  buttonChecks: readonly AdCheck[]
  callToAction: string
  disabled: boolean
  hint?: string | undefined
  id: string
  link: string | null
  linkChecks: readonly AdCheck[]
  onChange: (key: SharedKey, value: string | null) => void
}) {
  return (
    <>
      <LabelledInput
        checks={linkChecks}
        disabled={disabled}
        hint={hint}
        id={`${id}-link`}
        inputMode="url"
        label="Website Link"
        onChange={(value) => {
          onChange("link", blankToNull(value))
        }}
        value={link ?? ""}
      />
      <ButtonSelect
        allowed={allowedButtons}
        checks={buttonChecks}
        disabled={disabled}
        hint={hint}
        id={`${id}-button`}
        label="Button"
        onChange={(value) => {
          if (value) onChange("call_to_action", value)
        }}
        value={callToAction}
      />
    </>
  )
}
