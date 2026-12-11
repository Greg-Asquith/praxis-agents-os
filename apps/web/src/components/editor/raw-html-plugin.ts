// apps/web/src/components/editor/raw-html-plugin.ts

import {
  addExportVisitor$,
  addImportVisitor$,
  addLexicalNode$,
  realmPlugin,
  type LexicalExportVisitor,
  type MdastImportVisitor,
} from "@mdxeditor/editor"
import {
  $createParagraphNode,
  $isElementNode,
  $isRootOrShadowRoot,
  TextNode,
  type EditorConfig,
  type LexicalNode,
  type SerializedTextNode,
} from "lexical"
import type { Html } from "mdast"

// HTML and prompt tags such as <instructions> are kept as their exact source
// text: shown as text, never rendered, and written back unchanged.
class RawHtmlNode extends TextNode {
  static override getType() {
    return "raw-html"
  }

  static override clone(node: RawHtmlNode) {
    return new RawHtmlNode(node.__text, node.__key)
  }

  static override importJSON(json: SerializedTextNode) {
    return new RawHtmlNode(json.text)
  }

  override exportJSON(): SerializedTextNode {
    return { ...super.exportJSON(), type: "raw-html" }
  }

  override createDOM(config: EditorConfig) {
    const element = super.createDOM(config)
    element.dataset["rawHtml"] = ""
    return element
  }
}

function $isRawHtmlNode(node: LexicalNode | null | undefined): node is RawHtmlNode {
  return node instanceof RawHtmlNode
}

const importVisitor: MdastImportVisitor<Html> = {
  testNode: "html",
  visitNode({ mdastNode, lexicalParent }) {
    if (!$isElementNode(lexicalParent)) return
    const node = new RawHtmlNode(mdastNode.value)
    // Block-level HTML sits in the document root, which only holds blocks.
    lexicalParent.append(
      $isRootOrShadowRoot(lexicalParent) ? $createParagraphNode().append(node) : node
    )
  },
  // Runs before MDXEditor's own HTML visitor, which would render the tags.
  priority: 100,
}

const exportVisitor: LexicalExportVisitor<RawHtmlNode, Html> = {
  testLexicalNode: $isRawHtmlNode,
  visitLexicalNode({ lexicalNode, mdastParent, actions }) {
    actions.appendToParent(mdastParent, { type: "html", value: lexicalNode.getTextContent() })
  },
  priority: 100,
}

export const rawHtmlPlugin = realmPlugin({
  init(realm) {
    realm.pubIn({
      [addLexicalNode$]: RawHtmlNode,
      [addImportVisitor$]: importVisitor,
      [addExportVisitor$]: exportVisitor,
    })
  },
})
