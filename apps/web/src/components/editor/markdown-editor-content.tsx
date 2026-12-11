// apps/web/src/components/editor/markdown-editor-content.tsx

import {
  createContext,
  use,
  useEffect,
  useEffectEvent,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react"
import {
  $isTableNode,
  activeEditor$,
  applyFormat$,
  applyListType$,
  codeBlockPlugin,
  contentEditableRef$,
  convertSelectionToNode$,
  currentBlockType$,
  currentFormat$,
  currentListType$,
  currentSelection$,
  frontmatterPlugin,
  headingsPlugin,
  insertTable$,
  IS_BOLD,
  IS_ITALIC,
  linkPlugin,
  listsPlugin,
  markdownShortcutPlugin,
  MDXEditor,
  quotePlugin,
  readOnly$,
  rootEditor$,
  tablePlugin,
  thematicBreakPlugin,
  addTopAreaChild$,
  realmPlugin,
  useCodeBlockEditorContext,
  type CodeBlockEditorDescriptor,
  type MDXEditorMethods,
} from "@mdxeditor/editor"
import "@/components/editor/markdown-editor.css"
import { useCellValues, usePublisher } from "@mdxeditor/gurx"
import { $createLinkNode, $isLinkNode, $toggleLink, type LinkNode } from "@lexical/link"
import { $createHeadingNode } from "@lexical/rich-text"
import {
  $createParagraphNode,
  $createTextNode,
  $getNearestNodeFromDOMNode,
  $getSelection,
  getNearestEditorFromDOMNode,
  $isRangeSelection,
  CAN_REDO_COMMAND,
  CAN_UNDO_COMMAND,
  COMMAND_PRIORITY_CRITICAL,
  REDO_COMMAND,
  UNDO_COMMAND,
  type LexicalEditor,
  type LexicalNode,
} from "lexical"

import { EditorToolbar } from "@/components/editor/editor-toolbar"
import { rawHtmlPlugin } from "@/components/editor/raw-html-plugin"
import type { EditorCommand, EditorFormats, EditorTableAction } from "@/lib/editor-commands"
import { cn } from "@/lib/utils"

export type MarkdownEditorProps = {
  className?: string
  disabled?: boolean
  focusRef?: (node: HTMLElement | null) => void
  // On the outer box, so links to the field scroll to it.
  id?: string
  invalid?: boolean
  label: string
  onChange: (value: string) => void
  value: string
}

// Code blocks edit as plain text, without CodeMirror and its language packs.
const PLAIN_CODE_BLOCK: CodeBlockEditorDescriptor = {
  priority: 0,
  match: () => true,
  Editor: PlainCodeBlockEditor,
}

// Lets a card focus the document, as it does a text field it reveals.
const FocusRefContext = createContext<((node: HTMLElement | null) => void) | undefined>(undefined)

// The shared toolbar, mounted without MDXEditor's own toolbar wrapper and styles.
const toolbarPlugin = realmPlugin({
  init(realm) {
    realm.pub(addTopAreaChild$, MarkdownToolbar)
  },
})

function createPlugins() {
  return [
    headingsPlugin({ allowedHeadingLevels: [1, 2, 3, 4, 5, 6] }),
    listsPlugin(),
    quotePlugin(),
    thematicBreakPlugin(),
    tablePlugin(),
    linkPlugin({ disableAutoLink: true }),
    frontmatterPlugin(),
    codeBlockPlugin({ codeBlockEditorDescriptors: [PLAIN_CODE_BLOCK] }),
    markdownShortcutPlugin(),
    rawHtmlPlugin(),
    toolbarPlugin(),
  ]
}

// Edits Markdown as a document. The value only changes when a person edits it:
// MDXEditor's tidying on load never reaches onChange, so an untouched document
// saves exactly as it was.
export function MarkdownEditorContent({
  className,
  disabled = false,
  focusRef,
  id,
  invalid,
  label,
  onChange,
  value,
}: MarkdownEditorProps) {
  const editorRef = useRef<MDXEditorMethods>(null)
  // The value the editor holds, so a value set from outside reloads it.
  const editorValue = useRef(value)
  const [plugins] = useState(createPlugins)

  useEffect(() => {
    if (value !== editorValue.current) {
      editorValue.current = value
      editorRef.current?.setMarkdown(value)
    }
  }, [value])

  return (
    <div
      aria-invalid={invalid}
      className={cn(
        "border-input focus-within:border-ring focus-within:ring-ring/50 aria-invalid:border-destructive min-w-0 overflow-hidden rounded-lg border bg-transparent focus-within:ring-[3px]",
        className
      )}
      id={id}
    >
      <FocusRefContext value={focusRef}>
        <MDXEditor
          className="mdx-editor"
          contentEditableClassName="mdx-content"
          markdown={value}
          onChange={(markdown, initialMarkdownNormalize) => {
            if (!initialMarkdownNormalize && markdown !== editorValue.current) {
              editorValue.current = markdown
              onChange(markdown)
            }
          }}
          plugins={plugins}
          readOnly={disabled}
          ref={editorRef}
          suppressHtmlProcessing
          toMarkdownOptions={{ bullet: "-", rule: "-" }}
          translation={(key, defaultValue, interpolations = {}) =>
            key === "contentArea.editableMarkdown"
              ? label
              : Object.entries(interpolations).reduce(
                  (text, [name, part]) => text.replaceAll(`{{${name}}}`, String(part)),
                  defaultValue
                )
          }
        />
      </FocusRefContext>
    </div>
  )
}

function MarkdownToolbar() {
  const [
    activeEditor,
    blockType,
    contentEditableRef,
    format,
    listType,
    readOnly,
    rootEditor,
    selection,
  ] = useCellValues(
    activeEditor$,
    currentBlockType$,
    contentEditableRef$,
    currentFormat$,
    currentListType$,
    readOnly$,
    rootEditor$,
    currentSelection$
  )
  const focusRef = use(FocusRefContext)
  const applyFormat = usePublisher(applyFormat$)
  const applyListType = usePublisher(applyListType$)
  const convertSelectionToNode = usePublisher(convertSelectionToNode$)
  const insertTable = usePublisher(insertTable$)
  const history = useHistoryState(activeEditor)
  const link = useMemo(
    () => (selection === null ? null : linkAtSelection(activeEditor)),
    [activeEditor, selection]
  )

  const cellEditor = useFocusedCellEditor(rootEditor)

  const reportElement = useEffectEvent((element: HTMLElement | null) => {
    focusRef?.(element)
  })
  useEffect(() => {
    reportElement(contentEditableRef?.current ?? null)
  }, [contentEditableRef])

  const formats: EditorFormats = {
    block: blockType === "h1" || blockType === "h2" || blockType === "h3" ? blockType : "p",
    bold: (format & IS_BOLD) !== 0,
    canRedo: history.canRedo,
    canUndo: history.canUndo,
    inTable: cellEditor !== null,
    insertOrderedList: listType === "number",
    insertUnorderedList: listType === "bullet",
    italic: (format & IS_ITALIC) !== 0,
    link,
    underline: false,
  }

  function runCommand(command: EditorCommand) {
    if (command.name === "bold" || command.name === "italic" || command.name === "underline") {
      applyFormat(command.name)
    } else if (command.name === "insertUnorderedList" || command.name === "insertOrderedList") {
      const listName = command.name === "insertUnorderedList" ? "bullet" : "number"
      applyListType(listType === listName ? "" : listName)
    } else if (command.name === "block") {
      const block = command.value
      convertSelectionToNode(() =>
        block === "p" ? $createParagraphNode() : $createHeadingNode(block)
      )
    } else if (command.name === "link") {
      setLink(activeEditor, command.href)
    } else if (command.name === "table") {
      if (command.action === "insertTable") {
        insertTable({ rows: 3, columns: 3 })
      } else {
        runTableAction(rootEditor, cellEditor, command.action)
      }
    } else if (command.name === "undo" || command.name === "redo") {
      activeEditor?.dispatchCommand(
        command.name === "undo" ? UNDO_COMMAND : REDO_COMMAND,
        undefined
      )
    }
  }

  return <EditorToolbar disabled={readOnly} formats={formats} markdown onCommand={runCommand} />
}

// The editor of the table cell that has focus. MDXEditor only makes a cell its
// active editor once the selection changes inside it, which a click doesn't do.
function useFocusedCellEditor(rootEditor: LexicalEditor | null) {
  const [cellEditor, setCellEditor] = useState<LexicalEditor | null>(null)
  useEffect(() => {
    const root = rootEditor?.getRootElement()
    if (!root) return
    // Toolbar menus open outside the document, so they never clear the cell.
    const onFocusIn = (event: FocusEvent) => {
      const target = event.target
      setCellEditor(
        target instanceof HTMLElement && target.closest("td, th")
          ? getNearestEditorFromDOMNode(target)
          : null
      )
    }
    root.addEventListener("focusin", onFocusIn)
    return () => {
      root.removeEventListener("focusin", onFocusIn)
    }
  }, [rootEditor])
  return cellEditor
}

function useHistoryState(editor: LexicalEditor | null) {
  const [history, setHistory] = useState({ canRedo: false, canUndo: false })
  useEffect(() => {
    if (!editor) return
    const unregisterUndo = editor.registerCommand(
      CAN_UNDO_COMMAND,
      (canUndo) => {
        setHistory((current) => ({ ...current, canUndo }))
        return false
      },
      COMMAND_PRIORITY_CRITICAL
    )
    const unregisterRedo = editor.registerCommand(
      CAN_REDO_COMMAND,
      (canRedo) => {
        setHistory((current) => ({ ...current, canRedo }))
        return false
      },
      COMMAND_PRIORITY_CRITICAL
    )
    return () => {
      unregisterUndo()
      unregisterRedo()
    }
  }, [editor])
  return history
}

function $closestLink(node: LexicalNode | null): LinkNode | null {
  for (let current = node; current !== null; current = current.getParent()) {
    if ($isLinkNode(current)) return current
  }
  return null
}

// The address of the link at the cursor. Node methods only work inside read.
function linkAtSelection(editor: LexicalEditor | null): string | null {
  return (
    editor?.getEditorState().read(() => {
      const selection = $getSelection()
      return $isRangeSelection(selection)
        ? ($closestLink(selection.anchor.getNode())?.getURL() ?? null)
        : null
    }) ?? null
  )
}

// Matches the email editor: edit or remove the link at the cursor, insert the
// address as linked text at a collapsed cursor, or link the selected text.
function setLink(editor: LexicalEditor | null, href: string) {
  editor?.update(() => {
    const selection = $getSelection()
    if (!$isRangeSelection(selection)) return
    const existing = $closestLink(selection.anchor.getNode())
    if (existing && href) {
      existing.setURL(href)
    } else if (existing) {
      for (const child of existing.getChildren()) {
        existing.insertBefore(child)
      }
      existing.remove()
    } else if (href && selection.isCollapsed()) {
      selection.insertNodes([$createLinkNode(href).append($createTextNode(href))])
    } else if (href) {
      $toggleLink(href)
    }
  })
  editor?.focus()
}

// MDXEditor keeps each table as one node, with a nested editor per cell. The
// cursor's cell gives the row and column; each row starts with a tool cell.
function runTableAction(
  rootEditor: LexicalEditor | null,
  cellEditor: LexicalEditor | null,
  action: EditorTableAction
) {
  const cell = cellEditor?.getRootElement()?.closest("td, th")
  const row = cell?.parentElement
  if (!cell || !row?.parentElement) return
  const rowIndex = Array.from(row.parentElement.children).indexOf(row)
  const columnIndex = Array.from(row.children).indexOf(cell) - 1
  rootEditor?.update(() => {
    const table = $getNearestNodeFromDOMNode(cell)
    if (!$isTableNode(table)) return
    if (action === "addRow") table.insertRowAt(rowIndex + 1)
    else if (action === "addColumn") table.insertColumnAt(columnIndex + 1)
    else if (action === "removeRow") table.deleteRowAt(rowIndex)
    else if (action === "removeColumn") table.deleteColumnAt(columnIndex)
  })
}

function PlainCodeBlockEditor({ code }: { code: string }) {
  const { setCode } = useCodeBlockEditorContext()
  return (
    <textarea
      aria-label="Code"
      className="bg-muted block field-sizing-content min-h-16 w-full resize-none rounded-md px-3 py-2 font-mono text-xs outline-none"
      defaultValue={code}
      onChange={(event) => {
        setCode(event.currentTarget.value)
      }}
      // Lexical would otherwise treat Enter and Backspace as edits around the block.
      onKeyDown={(event: KeyboardEvent) => {
        event.stopPropagation()
      }}
      spellCheck={false}
    />
  )
}
