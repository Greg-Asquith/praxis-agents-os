// apps/web/src/lib/editor-commands.ts

export const EDITOR_BLOCKS = ["p", "h1", "h2", "h3"] as const
export type EditorBlock = (typeof EDITOR_BLOCKS)[number]

export const EDITOR_TOGGLES = [
  "bold",
  "italic",
  "underline",
  "insertUnorderedList",
  "insertOrderedList",
] as const
export type EditorToggle = (typeof EDITOR_TOGGLES)[number]

export const EDITOR_TABLE_ACTIONS = [
  "insertTable",
  "addRow",
  "addColumn",
  "removeRow",
  "removeColumn",
] as const
export type EditorTableAction = (typeof EDITOR_TABLE_ACTIONS)[number]

export type EditorCommand =
  | { name: EditorToggle | "undo" | "redo" }
  | { name: "block"; value: EditorBlock }
  | { name: "color"; value: string }
  | { name: "link"; href: string }
  | { name: "table"; action: EditorTableAction }

export type EditorFormats = Record<EditorToggle, boolean> & {
  block: EditorBlock
  canRedo: boolean
  canUndo: boolean
  inTable: boolean
  link: string | null
}

export const EMPTY_EDITOR_FORMATS: EditorFormats = {
  block: "p",
  bold: false,
  canRedo: false,
  canUndo: false,
  inTable: false,
  insertOrderedList: false,
  insertUnorderedList: false,
  italic: false,
  link: null,
  underline: false,
}
