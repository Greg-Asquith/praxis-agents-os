// apps/web/src/integrations/meta_ads/components/url-tags-field.tsx

import { LabelledInput } from "@/integrations/meta_ads/components/editor-fields"
import { checksFor, type AdRow } from "@/integrations/meta_ads/lib/create-ads-checks"
import { blankToNull } from "@/integrations/meta_ads/lib/create-ads-edits"

/** The tags added to the end of an ad's links. */
export function UrlTagsField({
  disabled,
  hint,
  id,
  onChange,
  row,
}: {
  disabled: boolean
  hint?: string | undefined
  id: string
  onChange: (value: string | null) => void
  row: AdRow
}) {
  return (
    <LabelledInput
      checks={checksFor(row, "url_tags")}
      disabled={disabled}
      hint={hint}
      id={`${id}-tags`}
      label="URL Tags"
      onChange={(value) => {
        onChange(blankToNull(value))
      }}
      placeholder="None, for example utm_source=meta"
      value={row.urlTags ?? ""}
    />
  )
}
