// apps/web/src/components/ui/filter-menu.tsx

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { cn } from "@/lib/utils"

// One quiet menu that names the current choice, for a view filter with a few fixed options.
export function FilterMenu<T extends string>({
  ariaLabel,
  className,
  disabled = false,
  label,
  onChange,
  options,
  value,
}: {
  ariaLabel: string
  className?: string
  disabled?: boolean
  // Muted words before the choice, such as "Showing".
  label?: string
  onChange: (value: T) => void
  options: readonly { value: T; label: string }[]
  value: T
}) {
  return (
    <Select
      disabled={disabled}
      onValueChange={(next) => {
        const chosen = options.find((option) => option.value === next)
        if (chosen) onChange(chosen.value)
      }}
      value={value}
    >
      <SelectTrigger
        aria-label={ariaLabel}
        className={cn(
          "hover:bg-muted max-w-64 gap-1 border-transparent px-2 font-medium dark:bg-transparent",
          className
        )}
        size="sm"
      >
        {label ? <span className="text-muted-foreground font-normal">{label}</span> : null}
        <SelectValue className="truncate" />
      </SelectTrigger>
      <SelectContent align="start">
        {options.map((option) => (
          <SelectItem key={option.value} value={option.value}>
            {option.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}
