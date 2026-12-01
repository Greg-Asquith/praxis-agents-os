// apps/web/src/integrations/google_ads/components/entry-mode-links.tsx

import { Button } from "@/components/ui/button"

// Offers the other ways to enter a value as plain links under the one in use.
export function EntryModeLinks<T extends string>({
  disabled,
  mode,
  modes,
  onChange,
}: {
  disabled: boolean
  mode: T
  modes: readonly { value: T; label: string }[]
  onChange: (mode: T) => void
}) {
  return (
    <div className="text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
      <span>Or</span>
      {modes
        .filter((option) => option.value !== mode)
        .map((option) => (
          <Button
            className="h-auto p-0"
            disabled={disabled}
            key={option.value}
            onClick={() => {
              onChange(option.value)
            }}
            type="button"
            variant="link"
          >
            {option.label}
          </Button>
        ))}
    </div>
  )
}
