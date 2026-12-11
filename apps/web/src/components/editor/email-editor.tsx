// apps/web/src/components/editor/email-editor.tsx

import { useEffect, useEffectEvent, useRef, useState } from "react"

import { EditorToolbar } from "@/components/editor/editor-toolbar"
import { PlaceholderMenu } from "@/components/editor/placeholder-menu"
import { EMPTY_EDITOR_FORMATS } from "@/lib/editor-commands"
import { EMAIL_EDITOR_FRAME_PATH } from "@/lib/frame-messages"
import { useFrameChannel } from "@/lib/use-frame-channel"
import { cn } from "@/lib/utils"

const MIN_HEIGHT = 160
const MAX_HEIGHT = 600

// Edits an email as it will be sent. With placeholders (a mail merge's
// columns), {{column}} and {{column|fallback}} show as chips the menu inserts.
// Jodit runs in an opaque-origin frame on its own route, and the field only
// changes when a person edits the email. Mount it on pending approval cards
// only: each frame downloads its own copy of the editor, because opaque
// origins don't share the browser cache.
export function EmailEditor({
  className,
  disabled,
  id,
  label,
  onChange,
  placeholders,
  value,
}: {
  className?: string
  disabled: boolean
  id: string
  label: string
  onChange: (value: string) => void
  placeholders?: readonly string[]
  value: string
}) {
  const [formats, setFormats] = useState(EMPTY_EDITOR_FORMATS)
  const [height, setHeight] = useState(MIN_HEIGHT)
  // The HTML the frame holds, so a value the card sets from outside reloads it.
  const frameValue = useRef(value)
  // Frame edits not yet rendered; one arriving late is an echo, not an outside value.
  const unseenEdits = useRef(new Set<string>())
  const columns = placeholders ? [...placeholders] : null
  const columnsKey = columns?.join(",") ?? null
  const { frameRef, post } = useFrameChannel((message, reply) => {
    if (message.type === "ready") {
      frameValue.current = value
      reply({ type: "load", html: value, readOnly: disabled, placeholders: columns })
    } else if (message.type === "change") {
      frameValue.current = message.html
      unseenEdits.current.add(message.html)
      onChange(message.html)
    } else if (message.type === "formats") {
      setFormats(message.formats)
    } else {
      setHeight(Math.min(Math.max(message.px + 24, MIN_HEIGHT), MAX_HEIGHT))
    }
  })

  // Columns reach the frame through their own effect, so they don't reload it.
  const reload = useEffectEvent(() => {
    frameValue.current = value
    post({ type: "load", html: value, readOnly: disabled, placeholders: columns })
  })

  useEffect(() => {
    if (value === frameValue.current) {
      unseenEdits.current.clear()
    } else if (!unseenEdits.current.has(value)) {
      reload()
    }
  }, [value])

  useEffect(() => {
    if (columnsKey !== null) {
      post({ type: "placeholders", columns: columnsKey ? columnsKey.split(",") : [] })
    }
  }, [columnsKey, post])

  useEffect(() => {
    post({ type: "readOnly", value: disabled })
  }, [disabled, post])

  return (
    <div
      className={cn(
        "border-input focus-within:border-ring focus-within:ring-ring/50 min-w-0 overflow-hidden rounded-lg border bg-white focus-within:ring-[3px]",
        className
      )}
    >
      <EditorToolbar
        disabled={disabled}
        formats={formats}
        onCommand={(command) => {
          post({ type: "command", command })
        }}
      >
        {placeholders ? (
          <PlaceholderMenu
            columns={placeholders}
            disabled={disabled}
            onInsert={(column) => {
              post({ type: "insertPlaceholder", column })
            }}
          />
        ) : null}
      </EditorToolbar>
      <iframe
        className="block w-full"
        id={id}
        ref={frameRef}
        sandbox="allow-scripts"
        src={EMAIL_EDITOR_FRAME_PATH}
        style={{ height }}
        title={label}
      />
    </div>
  )
}
