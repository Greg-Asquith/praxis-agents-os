// apps/web/src/integrations/meta_ads/components/editor-fields.tsx

import type { ReactNode } from "react"

import { fieldLabelClass, fieldWellClass } from "@/components/tool-ui/field-styles"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { CheckMessages } from "@/integrations/meta_ads/components/field-notes"
import { hasError, type AdCheck } from "@/integrations/meta_ads/lib/create-ads-checks"
import { cn } from "@/lib/utils"

const NO_CHECKS: readonly AdCheck[] = []

/** A label, its control, and the checks about it. */
export function EditorField({
  checks = NO_CHECKS,
  children,
  counter,
  hint,
  id,
  label,
}: {
  checks?: readonly AdCheck[] | undefined
  children: ReactNode
  counter?: ReactNode
  // Says more about the field beside its label, such as who it applies to.
  hint?: string | undefined
  id: string
  label: string
}) {
  return (
    <div className="grid min-w-0 gap-1">
      <div className="flex items-baseline justify-between gap-2">
        <label className={fieldLabelClass} htmlFor={id}>
          {label}
        </label>
        {counter ?? (hint ? <span className="text-muted-foreground text-xs">{hint}</span> : null)}
      </div>
      {children}
      <CheckMessages checks={checks} />
    </div>
  )
}

export function LabelledInput({
  accessibleLabel,
  checks = NO_CHECKS,
  counter,
  disabled,
  hint,
  id,
  inputMode,
  label,
  onChange,
  placeholder,
  value,
}: {
  accessibleLabel?: string | undefined
  checks?: readonly AdCheck[] | undefined
  counter?: ReactNode
  disabled: boolean
  hint?: string | undefined
  id: string
  inputMode?: "url" | undefined
  label: string
  onChange: (value: string) => void
  placeholder?: string | undefined
  value: string
}) {
  return (
    <EditorField checks={checks} counter={counter} hint={hint} id={id} label={label}>
      <Input
        aria-invalid={hasError(checks)}
        aria-label={accessibleLabel}
        className={cn(fieldWellClass, "min-w-0")}
        disabled={disabled}
        id={id}
        inputMode={inputMode}
        onChange={(event) => {
          onChange(event.currentTarget.value)
        }}
        placeholder={placeholder}
        value={value}
      />
    </EditorField>
  )
}

export function LabelledSelect({
  accessibleLabel,
  checks = NO_CHECKS,
  disabled,
  hint,
  id,
  label,
  onChange,
  options,
  value,
}: {
  accessibleLabel?: string | undefined
  checks?: readonly AdCheck[] | undefined
  disabled: boolean
  hint?: string | undefined
  id: string
  label: string
  onChange: (value: string) => void
  options: readonly { value: string; label: string }[]
  value: string
}) {
  return (
    <EditorField checks={checks} hint={hint} id={id} label={label}>
      <Select<string>
        disabled={disabled}
        onValueChange={(next) => {
          if (next !== null) onChange(next)
        }}
        value={value}
      >
        <SelectTrigger
          aria-invalid={hasError(checks)}
          aria-label={accessibleLabel}
          className={cn(fieldWellClass, "h-8")}
          id={id}
        >
          <SelectValue />
        </SelectTrigger>
        <SelectContent align="start">
          <SelectGroup>
            {options.map((option) => (
              <SelectItem key={option.value} label={option.label} value={option.value}>
                {option.label}
              </SelectItem>
            ))}
          </SelectGroup>
        </SelectContent>
      </Select>
    </EditorField>
  )
}
