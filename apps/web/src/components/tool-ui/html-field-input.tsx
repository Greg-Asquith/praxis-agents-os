// apps/web/src/components/tool-ui/html-field-input.tsx

import { useState } from "react"
import { CodeIcon, EyeIcon } from "lucide-react"

import { HtmlContentFrame } from "@/components/tool-ui/html-content-frame"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"

export function HtmlFieldInput({
  disabled,
  id,
  label,
  onChange,
  value,
}: {
  disabled: boolean
  id: string
  label: string
  onChange: (value: string) => void
  value: string
}) {
  const [editing, setEditing] = useState(false)
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      {editing ? (
        <Textarea
          className="field-sizing-content max-h-120 min-h-80 font-mono text-xs md:text-xs"
          disabled={disabled}
          id={id}
          onChange={(event) => {
            onChange(event.currentTarget.value)
          }}
          value={value}
        />
      ) : (
        <HtmlContentFrame
          className="border-input h-80 rounded-lg border"
          html={value}
          title={label}
        />
      )}
      <Button
        className="-ml-2 self-start"
        onClick={() => {
          setEditing(!editing)
        }}
        size="sm"
        type="button"
        variant="ghost"
      >
        {editing ? <EyeIcon data-icon="inline-start" /> : <CodeIcon data-icon="inline-start" />}
        {editing ? "Show Preview" : "Edit HTML"}
      </Button>
    </div>
  )
}
