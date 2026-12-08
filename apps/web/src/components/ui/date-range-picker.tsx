// apps/web/src/components/ui/date-range-picker.tsx

import { useState } from "react"
import { CalendarIcon } from "lucide-react"
import type { DateRange } from "react-day-picker"

import { Button } from "@/components/ui/button"
import { Calendar } from "@/components/ui/calendar"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { formatDay, parseDay, type DayRange } from "@/lib/days"

// A button naming the chosen days that opens a calendar to pick a new first and last day.
export function DateRangePicker({
  ariaLabel,
  latestDay,
  maxDays,
  onChange,
  value,
}: {
  ariaLabel: string
  latestDay?: string
  maxDays?: number
  onChange: (value: DayRange) => void
  value: DayRange
}) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState<DateRange>()
  const selected = { from: parseDay(value.from), to: parseDay(value.to) }
  const latest = latestDay ? parseDay(latestDay) : undefined

  return (
    <Popover
      onOpenChange={(next) => {
        setDraft(undefined)
        setOpen(next)
      }}
      open={open}
    >
      <PopoverTrigger render={<Button aria-label={ariaLabel} size="sm" variant="outline" />}>
        <CalendarIcon data-icon="inline-start" />
        {new Intl.DateTimeFormat(undefined, {
          day: "numeric",
          month: "short",
          year: "numeric",
        }).formatRange(selected.from, selected.to)}
      </PopoverTrigger>
      <PopoverContent align="end" className="w-auto p-0">
        <Calendar
          defaultMonth={selected.to}
          mode="range"
          onSelect={(next) => {
            setDraft(next)
            if (next.from && next.to) {
              onChange({ from: formatDay(next.from), to: formatDay(next.to) })
              setOpen(false)
            }
          }}
          required
          resetOnSelect
          selected={draft ?? selected}
          {...(latest ? { disabled: { after: latest }, endMonth: latest } : {})}
          {...(maxDays ? { max: maxDays - 1 } : {})}
        />
      </PopoverContent>
    </Popover>
  )
}
