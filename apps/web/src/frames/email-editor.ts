// apps/web/src/frames/email-editor.ts

import { Jodit } from "jodit/esm/jodit.js"
import "jodit/esm/plugins/backspace/backspace.js"
import "jodit/esm/plugins/bold/bold.js"
import "jodit/esm/plugins/clean-html/clean-html.js"
import "jodit/esm/plugins/clipboard/clipboard.js"
import "jodit/esm/plugins/color/color.js"
import "jodit/esm/plugins/delete/delete.js"
import "jodit/esm/plugins/enter/enter.js"
import "jodit/esm/plugins/format-block/format-block.js"
import "jodit/esm/plugins/hotkeys/hotkeys.js"
import "jodit/esm/plugins/indent/indent.js"
import "jodit/esm/plugins/key-arrow-outside/key-arrow-outside.js"
import "jodit/esm/plugins/link/link.js"
import "jodit/esm/plugins/ordered-list/ordered-list.js"
import "jodit/esm/plugins/paste/paste.js"
import "jodit/esm/plugins/paste-from-word/paste-from-word.js"
import "jodit/esm/plugins/redo-undo/redo-undo.js"
import "jodit/esm/plugins/resize-cells/resize-cells.js"
import "jodit/esm/plugins/select-cells/select-cells.js"
import "jodit/esm/plugins/table/table.js"
import "jodit/esm/plugins/table-keyboard-navigation/table-keyboard-navigation.js"
import "jodit/esm/plugins/wrap-nodes/wrap-nodes.js"
import { dataBind } from "jodit/esm/core/helpers/utils/data-bind.js"
import { Table } from "jodit/esm/modules/table/table.js"

import type { EditorCommand, EditorFormats, EditorTableAction } from "@/lib/editor-commands"
import { sanitizeEmailHtml } from "@/frames/email-sanitize"
import {
  addCaretSpaces,
  chipPlaceholders,
  markColumns,
  placeholderChip,
  unchipPlaceholders,
} from "@/frames/merge-placeholders"

export type EmailEditor = {
  command: (command: EditorCommand) => void
  insertPlaceholder: (column: string) => void
  // Columns turn placeholders into chips; null edits a plain email.
  load: (html: string, columns: readonly string[] | null) => void
  setColumns: (columns: readonly string[]) => void
  setReadOnly: (value: boolean) => void
  value: () => string
}

type EmailEditorEvents = {
  onChange: (html: string) => void
  onFormats: (formats: EditorFormats) => void
  onHeight: (px: number) => void
}

// The colour and cell resize plugins look the table module up by name, which
// only Jodit's full build registers.
Jodit.modules.Table = Table

const NEW_TABLE_CELL = '<td style="border: 1px solid #d1d5db; padding: 4px 8px;"><br></td>'
const NEW_TABLE_ROWS = `<tbody>${`<tr>${NEW_TABLE_CELL.repeat(3)}</tr>`.repeat(3)}</tbody>`

// Jodit edits the email's own DOM, so markup a person doesn't touch is kept
// byte for byte. These settings and plugins keep that true and run in the
// sandbox, so check both before changing either.
export function createEmailEditor(host: HTMLElement, events: EmailEditorEvents): EmailEditor {
  const doc = host.ownerDocument
  // Jodit hides the element it is given and builds the editor beside it.
  const source = doc.createElement("div")
  host.append(source)
  const editor = Jodit.make(source, {
    askBeforePasteFromWord: false,
    askBeforePasteHTML: false,
    cleanHTML: { fillEmptyParagraph: false },
    defaultActionOnPaste: "insert_clear_html",
    height: "auto",
    iframe: false,
    minHeight: 0,
    saveHeightInStorage: false,
    showCharsCounter: false,
    showWordsCounter: false,
    showXPathInStatusbar: false,
    statusbar: false,
    toolbar: false,
  })
  const area = editor.editor
  // Styling compares against defaults in a probe frame Jodit makes, but a frame
  // inside this sandbox has its own opaque origin and can't be read. Jodit's
  // fallback, this document's body, works the same here.
  dataBind(editor, "shadowRoot", doc.body)
  let loading = false
  let lastRange: Range | null = null
  let columns: ReadonlySet<string> | null = null

  editor.events.on("change", (html: string) => {
    if (!loading) {
      events.onChange(html)
    }
  })
  // Every paste is inserted through this hook, after Jodit's own clean-up.
  editor.events.on("beforePasteInsert", (html: unknown) => {
    if (typeof html !== "string") {
      return undefined
    }
    const clean = sanitizeEmailHtml(html)
    return columns ? chipPlaceholders(clean, columns) : clean
  })
  // Every value Jodit reports or returns saves chips as their placeholder text.
  editor.events.on("afterGetValueFromEditor", (result: { value: string }) => {
    result.value = unchipPlaceholders(result.value)
  })
  // Copied HTML carries chips as their placeholder text too, because Jodit's
  // paste clean-up drops the chip's attributes and would leave a bare span.
  // Jodit's copy handler runs on the editor first and records what it copied.
  let copied: string | null = null
  editor.events.on("afterCopy", (html: string) => {
    copied = html
  })
  for (const type of ["copy", "cut"]) {
    doc.addEventListener(type, (event) => {
      if (copied !== null && event instanceof ClipboardEvent) {
        event.clipboardData?.setData("text/html", unchipPlaceholders(copied))
      }
      copied = null
    })
  }
  doc.addEventListener("selectionchange", () => {
    const selection = doc.getSelection()
    if (selection?.rangeCount && area.contains(selection.anchorNode)) {
      lastRange = selection.getRangeAt(0).cloneRange()
      events.onFormats(readFormats())
    }
  })
  new ResizeObserver(() => {
    events.onHeight(Math.ceil(area.getBoundingClientRect().height))
  }).observe(area)

  // The nearest element around the cursor that matches, inside the email.
  function closest(selector: string): Element | null {
    const current = editor.s.current()
    const element = current instanceof Element ? current : (current?.parentElement ?? null)
    const match = element?.closest(selector)
    return match && area.contains(match) ? match : null
  }

  function readFormats(): EditorFormats {
    const heading = closest("h1, h2, h3")
    const link = closest("a")
    const text = closest("*")
    const style = text ? doc.defaultView?.getComputedStyle(text) : undefined
    return {
      block:
        heading?.tagName === "H1" ? "h1" : heading?.tagName === "H2" ? "h2" : heading ? "h3" : "p",
      bold: Number(style?.fontWeight) >= 600,
      canRedo: editor.history.canRedo(),
      canUndo: editor.history.canUndo(),
      inTable: closest("td, th") !== null,
      insertOrderedList: closest("ol") !== null,
      insertUnorderedList: closest("ul") !== null,
      italic: style?.fontStyle === "italic",
      link: link?.getAttribute("href") ?? null,
      // Underline isn't inherited in computed style, so look for its markup.
      underline: closest('u, [style*="underline"]') !== null,
    }
  }

  // A toolbar click or link popover takes focus from the frame, so put the
  // person's selection back before running their command.
  function restoreSelection() {
    if (!editor.s.isFocused()) {
      editor.s.focus()
      if (lastRange) {
        editor.s.selectRange(lastRange)
      }
    }
  }

  function setLink(href: string) {
    const existing = closest("a")
    if (existing) {
      if (href) {
        existing.setAttribute("href", href)
      } else {
        existing.replaceWith(...existing.childNodes)
      }
    } else if (href && editor.s.isCollapsed()) {
      const anchor = doc.createElement("a")
      anchor.setAttribute("href", href)
      anchor.textContent = href
      editor.s.insertNode(anchor)
    } else if (href) {
      for (const anchor of editor.s.wrapInTag("a")) {
        anchor.setAttribute("href", href)
      }
    }
    editor.synchronizeValues()
  }

  // A table can't sit inside a paragraph or heading, so it goes after one.
  function insertTable() {
    const table = doc.createElement("table")
    table.setAttribute("style", "border-collapse: collapse; width: 100%;")
    table.innerHTML = NEW_TABLE_ROWS
    const block = closest("p, h1, h2, h3, h4, h5, h6, blockquote, pre")
    if (block) {
      block.after(table)
    } else {
      editor.s.insertNode(table, false, false)
    }
    const cell = table.querySelector("td")
    if (cell) {
      editor.s.setCursorIn(cell)
    }
    editor.synchronizeValues()
  }

  function runTableAction(action: EditorTableAction) {
    if (action === "insertTable") {
      insertTable()
      return
    }
    const cell = closest("td, th")
    const table = cell?.closest("table")
    if (!(cell instanceof HTMLTableCellElement) || !table) {
      return
    }
    const tables = editor.getInstance<Table>(Table, editor.o)
    const row = cell.parentElement
    if (action === "addRow" && row instanceof HTMLTableRowElement) {
      tables.appendRow(table, row, true)
    } else if (action === "addColumn") {
      tables.appendColumn(table, cell, true)
    } else if (action === "removeRow" && row instanceof HTMLTableRowElement) {
      tables.removeRow(table, row.rowIndex)
    } else if (action === "removeColumn") {
      const [, column] = tables.formalCoordinate(table, cell)
      tables.removeColumn(table, column ?? 0)
    }
    editor.synchronizeValues()
  }

  return {
    command(command) {
      restoreSelection()
      if (command.name === "block") {
        editor.execCommand("formatBlock", false, command.value)
      } else if (command.name === "color") {
        editor.execCommand("forecolor", false, command.value)
      } else if (command.name === "link") {
        setLink(command.href)
      } else if (command.name === "table") {
        runTableAction(command.action)
      } else {
        editor.execCommand(command.name)
      }
      events.onFormats(readFormats())
    },
    insertPlaceholder(column) {
      if (!columns) {
        return
      }
      restoreSelection()
      const chip = placeholderChip(doc, `{{${column}}}`, column, undefined, columns)
      editor.s.insertNode(chip, false, false)
      addCaretSpaces(chip)
      editor.s.setCursorAfter(chip)
      editor.synchronizeValues()
    },
    load(html, placeholders) {
      loading = true
      try {
        columns = placeholders ? new Set(placeholders) : null
        const clean = sanitizeEmailHtml(html)
        editor.value = columns ? chipPlaceholders(clean, columns) : clean
        editor.history.clear()
      } finally {
        loading = false
      }
    },
    setColumns(placeholders) {
      if (columns) {
        columns = new Set(placeholders)
        markColumns(area, columns)
      }
    },
    setReadOnly(value) {
      editor.setReadOnly(value)
    },
    value: () => editor.value,
  }
}
