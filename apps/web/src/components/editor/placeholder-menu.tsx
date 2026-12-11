// apps/web/src/components/editor/placeholder-menu.tsx

import { BracesIcon, ChevronDownIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

// Inserts a mail merge placeholder for one of the recipients' columns at the
// cursor. The trigger doesn't take focus, so the cursor stays where it was.
export function PlaceholderMenu({
  columns,
  disabled,
  onInsert,
}: {
  columns: readonly string[]
  disabled: boolean
  onInsert: (column: string) => void
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button
            className="font-normal"
            disabled={disabled || columns.length === 0}
            onMouseDown={(event) => {
              event.preventDefault()
            }}
            size="sm"
            type="button"
            variant="ghost"
          />
        }
      >
        <BracesIcon data-icon="inline-start" />
        Insert Placeholder
        <ChevronDownIcon data-icon="inline-end" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {columns.map((column) => (
          <DropdownMenuItem
            className="font-mono"
            key={column}
            onClick={() => {
              onInsert(column)
            }}
          >
            {column}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
