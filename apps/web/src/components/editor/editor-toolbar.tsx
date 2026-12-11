// apps/web/src/components/editor/editor-toolbar.tsx

import { Fragment, useState, type MouseEvent, type ReactNode } from "react"
import {
  BoldIcon,
  ChevronDownIcon,
  ItalicIcon,
  LinkIcon,
  ListIcon,
  ListOrderedIcon,
  PaletteIcon,
  Redo2Icon,
  TableIcon,
  UnderlineIcon,
  Undo2Icon,
} from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Separator } from "@/components/ui/separator"
import { Toggle } from "@/components/ui/toggle"
import {
  EDITOR_BLOCKS,
  type EditorBlock,
  type EditorCommand,
  type EditorFormats,
  type EditorTableAction,
  type EditorToggle,
} from "@/lib/editor-commands"

const BLOCK_LABELS: Record<EditorBlock, string> = {
  p: "Paragraph",
  h1: "Heading 1",
  h2: "Heading 2",
  h3: "Heading 3",
}

const TOGGLES: { name: EditorToggle; label: string; shortcut?: string; icon: ReactNode }[] = [
  { name: "bold", label: "Bold", shortcut: "Mod+B", icon: <BoldIcon /> },
  { name: "italic", label: "Italic", shortcut: "Mod+I", icon: <ItalicIcon /> },
  { name: "underline", label: "Underline", shortcut: "Mod+U", icon: <UnderlineIcon /> },
]

const LISTS: { name: EditorToggle; label: string; icon: ReactNode }[] = [
  { name: "insertUnorderedList", label: "Bulleted List", icon: <ListIcon /> },
  { name: "insertOrderedList", label: "Numbered List", icon: <ListOrderedIcon /> },
]

const COLORS = [
  { label: "Black", value: "#111827" },
  { label: "Grey", value: "#6b7280" },
  { label: "Red", value: "#dc2626" },
  { label: "Orange", value: "#ea580c" },
  { label: "Green", value: "#16a34a" },
  { label: "Blue", value: "#2563eb" },
  { label: "Purple", value: "#9333ea" },
]

const TABLE_ACTIONS: { action: EditorTableAction; label: string; inTable: boolean }[] = [
  { action: "insertTable", label: "Insert Table", inTable: false },
  { action: "addRow", label: "Add Row Below", inTable: true },
  { action: "addColumn", label: "Add Column Right", inTable: true },
  { action: "removeRow", label: "Delete Row", inTable: true },
  { action: "removeColumn", label: "Delete Column", inTable: true },
]

// Marks menus as part of the editor, so the Markdown editor keeps the cursor's
// table cell active while one has focus.
const EDITOR_MENU = { "data-editor-dropdown": "true" }

// A button press must not take focus from the editor, or the selection the
// command applies to is lost.
function keepEditorFocus(event: MouseEvent) {
  event.preventDefault()
}

function shortcutLabel(label: string, shortcut: string | undefined) {
  return shortcut ? `${label} (${shortcut.replace("Mod", "Ctrl")})` : label
}

// One toolbar for every editor. It only shows formats and sends commands; each
// editor turns the commands into edits. Markdown can't hold underline or colour.
export function EditorToolbar({
  children,
  disabled,
  formats,
  markdown = false,
  onCommand,
}: {
  // Controls one editor adds after the shared ones.
  children?: ReactNode
  disabled: boolean
  formats: EditorFormats
  markdown?: boolean
  onCommand: (command: EditorCommand) => void
}) {
  return (
    <div
      aria-label="Formatting"
      className="bg-muted/40 flex flex-wrap items-center gap-0.5 border-b p-1"
      role="toolbar"
    >
      <IconButton
        disabled={disabled || !formats.canUndo}
        icon={<Undo2Icon />}
        label="Undo"
        onClick={() => {
          onCommand({ name: "undo" })
        }}
        shortcut="Mod+Z"
      />
      <IconButton
        disabled={disabled || !formats.canRedo}
        icon={<Redo2Icon />}
        label="Redo"
        onClick={() => {
          onCommand({ name: "redo" })
        }}
        shortcut="Mod+Shift+Z"
      />
      <ToolbarSeparator />
      <BlockMenu block={formats.block} disabled={disabled} onCommand={onCommand} />
      <ToolbarSeparator />
      {(markdown ? TOGGLES.filter((toggle) => toggle.name !== "underline") : TOGGLES).map(
        (toggle) => (
          <FormatToggle
            disabled={disabled}
            key={toggle.name}
            onCommand={onCommand}
            pressed={formats[toggle.name]}
            {...toggle}
          />
        )
      )}
      {markdown ? null : <ColorMenu disabled={disabled} onCommand={onCommand} />}
      <ToolbarSeparator />
      {LISTS.map((list) => (
        <FormatToggle
          disabled={disabled}
          key={list.name}
          onCommand={onCommand}
          pressed={formats[list.name]}
          {...list}
        />
      ))}
      <ToolbarSeparator />
      <LinkPopover disabled={disabled} link={formats.link} onCommand={onCommand} />
      <TableMenu disabled={disabled} inTable={formats.inTable} onCommand={onCommand} />
      {children ? <div className="ml-auto flex items-center">{children}</div> : null}
    </div>
  )
}

function ToolbarSeparator() {
  return <Separator className="mx-0.5 h-5" orientation="vertical" />
}

function IconButton({
  disabled,
  icon,
  label,
  onClick,
  shortcut,
}: {
  disabled: boolean
  icon: ReactNode
  label: string
  onClick: () => void
  shortcut?: string
}) {
  return (
    <Button
      aria-keyshortcuts={shortcut?.replace("Mod", "Control")}
      aria-label={label}
      disabled={disabled}
      onClick={onClick}
      onMouseDown={keepEditorFocus}
      size="icon-sm"
      title={shortcutLabel(label, shortcut)}
      type="button"
      variant="ghost"
    >
      {icon}
    </Button>
  )
}

function FormatToggle({
  disabled,
  icon,
  label,
  name,
  onCommand,
  pressed,
  shortcut,
}: {
  disabled: boolean
  icon: ReactNode
  label: string
  name: EditorToggle
  onCommand: (command: EditorCommand) => void
  pressed: boolean
  shortcut?: string
}) {
  return (
    <Toggle
      aria-keyshortcuts={shortcut?.replace("Mod", "Control")}
      aria-label={label}
      disabled={disabled}
      onMouseDown={keepEditorFocus}
      onPressedChange={() => {
        onCommand({ name })
      }}
      pressed={pressed}
      size="sm"
      title={shortcutLabel(label, shortcut)}
    >
      {icon}
    </Toggle>
  )
}

function BlockMenu({
  block,
  disabled,
  onCommand,
}: {
  block: EditorBlock
  disabled: boolean
  onCommand: (command: EditorCommand) => void
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button
            aria-label={`Text Style: ${BLOCK_LABELS[block]}`}
            className="w-28 justify-between font-normal"
            disabled={disabled}
            onMouseDown={keepEditorFocus}
            size="sm"
            type="button"
            variant="ghost"
          />
        }
      >
        {BLOCK_LABELS[block]}
        <ChevronDownIcon data-icon="inline-end" />
      </DropdownMenuTrigger>
      <DropdownMenuContent {...EDITOR_MENU}>
        <DropdownMenuRadioGroup
          onValueChange={(value: EditorBlock) => {
            onCommand({ name: "block", value })
          }}
          value={block}
        >
          {EDITOR_BLOCKS.map((value) => (
            <DropdownMenuRadioItem key={value} value={value}>
              {BLOCK_LABELS[value]}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function ColorMenu({
  disabled,
  onCommand,
}: {
  disabled: boolean
  onCommand: (command: EditorCommand) => void
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button
            aria-label="Text Colour"
            disabled={disabled}
            onMouseDown={keepEditorFocus}
            size="icon-sm"
            title="Text Colour"
            type="button"
            variant="ghost"
          />
        }
      >
        <PaletteIcon />
      </DropdownMenuTrigger>
      <DropdownMenuContent {...EDITOR_MENU}>
        {COLORS.map((color) => (
          <DropdownMenuItem
            key={color.value}
            onClick={() => {
              onCommand({ name: "color", value: color.value })
            }}
          >
            <span
              aria-hidden
              className="size-3.5 rounded-full border"
              style={{ backgroundColor: color.value }}
            />
            {color.label}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function TableMenu({
  disabled,
  inTable,
  onCommand,
}: {
  disabled: boolean
  inTable: boolean
  onCommand: (command: EditorCommand) => void
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button
            aria-label="Table"
            disabled={disabled}
            onMouseDown={keepEditorFocus}
            size="icon-sm"
            title="Table"
            type="button"
            variant="ghost"
          />
        }
      >
        <TableIcon />
      </DropdownMenuTrigger>
      <DropdownMenuContent {...EDITOR_MENU}>
        {TABLE_ACTIONS.map((item, index) => (
          <Fragment key={item.action}>
            {index === 1 ? <DropdownMenuSeparator /> : null}
            <DropdownMenuItem
              disabled={item.inTable && !inTable}
              onClick={() => {
                onCommand({ name: "table", action: item.action })
              }}
            >
              {item.label}
            </DropdownMenuItem>
          </Fragment>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function LinkPopover({
  disabled,
  link,
  onCommand,
}: {
  disabled: boolean
  link: string | null
  onCommand: (command: EditorCommand) => void
}) {
  const [open, setOpen] = useState(false)
  const [href, setHref] = useState("")
  return (
    <Popover
      onOpenChange={(nextOpen) => {
        setOpen(nextOpen)
        if (nextOpen) {
          setHref(link ?? "")
        }
      }}
      open={open}
    >
      <PopoverTrigger
        render={
          <Toggle
            aria-label="Link"
            disabled={disabled}
            onMouseDown={keepEditorFocus}
            pressed={link !== null}
            size="sm"
            title="Link"
          />
        }
      >
        <LinkIcon />
      </PopoverTrigger>
      <PopoverContent align="start" {...EDITOR_MENU}>
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            onCommand({ name: "link", href: href.trim() })
            setOpen(false)
          }}
        >
          <Input
            aria-label="Link Address"
            onChange={(event) => {
              setHref(event.currentTarget.value)
            }}
            placeholder="https://example.com"
            value={href}
          />
          <div className="flex justify-end gap-2">
            {link !== null ? (
              <Button
                onClick={() => {
                  onCommand({ name: "link", href: "" })
                  setOpen(false)
                }}
                size="sm"
                type="button"
                variant="ghost"
              >
                Remove Link
              </Button>
            ) : null}
            <Button disabled={!href.trim()} size="sm" type="submit">
              {link !== null ? "Update Link" : "Add Link"}
            </Button>
          </div>
        </form>
      </PopoverContent>
    </Popover>
  )
}
