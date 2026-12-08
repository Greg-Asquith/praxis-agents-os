// apps/web/src/features/schedules/components/schedule-brand-field.tsx

import { useQuery } from "@tanstack/react-query"

import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import { brandKitsQueryOptions } from "@/features/brand-kits/api/list-brand-kits"
import { confirmedBrandOptions, hasBrandOptions } from "@/features/brand-kits/brand-choice"
import { BrandSelect } from "@/features/brand-kits/components/brand-select"

// Hidden until the workspace or the deployment has a confirmed kit.
export function ScheduleBrandField({
  onChange,
  value,
}: {
  onChange: (brandKitId: string | null) => void
  value: string | null
}) {
  const listQuery = useQuery(brandKitsQueryOptions())
  const options = confirmedBrandOptions(listQuery.data)
  if (!hasBrandOptions(options)) return null

  return (
    <Field>
      <FieldLabel htmlFor="schedule-brand">Brand</FieldLabel>
      <BrandSelect id="schedule-brand" onChange={onChange} options={options} value={value} />
      <FieldDescription>
        Every run uses this brand. Automatic uses the only brand, or runs without one and says so.
      </FieldDescription>
    </Field>
  )
}
