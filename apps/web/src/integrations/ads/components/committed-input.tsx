// apps/web/src/integrations/ads/components/committed-input.tsx

import { useId, useState } from "react"

import { Input } from "@/components/ui/input"

/** What `onCommit` did with the text: nothing for taken, `false` for refused, or why it was refused. */
export type CommitOutcome = string | false | undefined

/** A table cell input that edits on leaving the field, so typing doesn't redraw the whole table.
 *
 * A refused edit puts `value` back, so the field always shows what the request holds. */
export function CommittedInput({
  ariaLabel,
  className,
  disabled,
  id,
  onCommit,
  placeholder,
  type,
  value,
}: {
  ariaLabel: string
  className?: string
  disabled: boolean
  id?: string
  onCommit: (value: string) => CommitOutcome
  placeholder?: string
  type?: string
  value: string
}) {
  const reasonId = useId()
  const [reason, setReason] = useState<string | null>(null)
  return (
    <>
      <Input
        key={value}
        aria-describedby={reason ? reasonId : undefined}
        aria-invalid={reason ? true : undefined}
        aria-label={ariaLabel}
        className={className ?? "h-7 text-sm"}
        defaultValue={value}
        disabled={disabled}
        id={id}
        onBlur={(event) => {
          const input = event.currentTarget
          const outcome = input.value === value ? undefined : onCommit(input.value)
          if (outcome !== undefined) input.value = value
          setReason(typeof outcome === "string" ? outcome : null)
        }}
        onClick={(event) => {
          event.stopPropagation()
        }}
        onKeyDown={(event) => {
          // The row opens on Enter and Space, which also need to reach this field as text.
          event.stopPropagation()
        }}
        placeholder={placeholder}
        type={type}
      />
      {reason ? (
        <span className="text-destructive order-last text-xs" id={reasonId} role="alert">
          {reason}
        </span>
      ) : null}
    </>
  )
}
