// apps/web/src/frames/merge-placeholders.ts

import { MERGE_PLACEHOLDER } from "@/lib/merge-placeholder"

// A chip's text is the placeholder's exact source, so copy, paste, and undo
// carry the source, and CSS draws the label. Saving turns each chip back into
// that text.
const CHIP = "data-merge-placeholder"
const SKIPPED = new Set(["SCRIPT", "STYLE", "TITLE", "TEXTAREA"])
// Jodit strips this from every value it returns, so the caret spaces never save.
const CARET_SPACE = "\uFEFF"

export const PLACEHOLDER_STYLES = `
[${CHIP}]{display:inline-block;font-size:0;line-height:1.4;margin:0 1px;padding:0 6px;border-radius:9999px;border:1px solid #c7d2fe;background:#eef2ff;color:#3730a3;vertical-align:baseline;cursor:default;user-select:all;white-space:nowrap}
[${CHIP}]::before{content:attr(data-column);font:500 12px/1.4 ui-sans-serif,system-ui,sans-serif}
[${CHIP}][data-fallback]::after{content:" or " attr(data-fallback);font:12px/1.4 ui-sans-serif,system-ui,sans-serif;color:#6366f1}
[${CHIP}][data-unknown]{border-color:#fcd34d;background:#fffbeb;color:#92400e}
[${CHIP}][data-unknown]::after{content:" not a column";font:12px/1.4 ui-sans-serif,system-ui,sans-serif;color:#b45309}`

export function placeholderChip(
  doc: Document,
  source: string,
  column: string,
  fallback: string | undefined,
  columns: ReadonlySet<string>
): HTMLElement {
  const chip = doc.createElement("span")
  chip.setAttribute(CHIP, "")
  chip.setAttribute("contenteditable", "false")
  chip.setAttribute("data-column", column)
  if (fallback?.trim()) {
    chip.setAttribute("data-fallback", fallback.trim())
  }
  chip.textContent = source
  markColumn(chip, columns)
  return chip
}

// Flags a chip whose column the recipients don't have, as the server would.
function markColumn(chip: Element, columns: ReadonlySet<string>) {
  const column = chip.getAttribute("data-column") ?? ""
  chip.toggleAttribute("data-unknown", !columns.has(column))
  if (columns.has(column)) {
    chip.removeAttribute("title")
  } else {
    chip.setAttribute("title", `No recipient column is called ${column}`)
  }
}

export function markColumns(root: ParentNode, columns: ReadonlySet<string>) {
  for (const chip of root.querySelectorAll(`[${CHIP}]`)) {
    markColumn(chip, columns)
  }
}

// Turns every placeholder in the HTML's text into a chip. Attributes such as
// href="{{url}}" stay as written. Chips that arrive in pasted HTML lose
// contenteditable to the sanitiser, so they're made again from their text.
export function chipPlaceholders(html: string, columns: ReadonlySet<string>): string {
  const template = document.createElement("template")
  template.innerHTML = html
  const root = template.content
  for (const chip of root.querySelectorAll(`[${CHIP}]`)) {
    chip.replaceWith(chip.textContent)
  }
  root.normalize()
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  const texts: Text[] = []
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (node instanceof Text && !SKIPPED.has(node.parentElement?.tagName ?? "")) {
      texts.push(node)
    }
  }
  for (const text of texts) {
    chipText(text, columns)
  }
  return template.innerHTML
}

function chipText(text: Text, columns: ReadonlySet<string>) {
  const value = text.data
  const pieces: Node[] = []
  let last = 0
  for (const match of value.matchAll(MERGE_PLACEHOLDER)) {
    const [source, column = ""] = match
    pieces.push(document.createTextNode(value.slice(last, match.index)))
    pieces.push(placeholderChip(document, source, column, match[2], columns))
    last = match.index + source.length
  }
  if (pieces.length === 0) {
    return
  }
  pieces.push(document.createTextNode(value.slice(last)))
  text.replaceWith(...pieces.filter((piece) => !(piece instanceof Text) || piece.data))
  for (const piece of pieces) {
    if (piece instanceof HTMLElement) {
      addCaretSpaces(piece)
    }
  }
}

// A caret can't sit beside an uneditable chip at the start or end of a block,
// so give it an invisible character to sit on.
export function addCaretSpaces(chip: HTMLElement) {
  if (!(chip.previousSibling instanceof Text)) {
    chip.before(CARET_SPACE)
  }
  if (!(chip.nextSibling instanceof Text)) {
    chip.after(CARET_SPACE)
  }
}

// The saved HTML: each chip becomes its placeholder text again.
export function unchipPlaceholders(html: string): string {
  if (!html.includes(CHIP)) {
    return html
  }
  const template = document.createElement("template")
  template.innerHTML = html
  for (const chip of template.content.querySelectorAll(`[${CHIP}]`)) {
    chip.replaceWith(chip.textContent)
  }
  return template.innerHTML
}
