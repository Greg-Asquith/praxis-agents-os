// apps/web/src/frames/editor-frame.ts

import joditStyles from "jodit/es2021/jodit.min.css?inline"

import { createEmailEditor, type EmailEditor } from "@/frames/email-editor"
import { keepLinksInert } from "@/frames/inert-links"
import { PLACEHOLDER_STYLES } from "@/frames/merge-placeholders"
import { readParentMessage, type FrameMessage } from "@/lib/frame-messages"

// Entry for /editor-frame.html: an opaque-origin page that edits one email and
// only exchanges HTML strings and toolbar commands with the card around it.
const style = document.createElement("style")
style.textContent = `${joditStyles}
.jodit-container:not(.jodit_inline){border:0;border-radius:0;background:transparent}
.jodit-workplace,.jodit-wysiwyg{min-height:0!important}
.jodit-wysiwyg{padding:0;outline:none}
${PLACEHOLDER_STYLES}`
document.head.append(style)

let channel: string | null = null
let editor: EmailEditor | null = null

// A read-only editor would otherwise follow a clicked link.
keepLinksInert(document.body)

function post(message: Exclude<FrameMessage, { type: "ready" }>) {
  window.parent.postMessage({ ...message, channel }, "*")
}

window.addEventListener("message", (event) => {
  const message = readParentMessage(event, window.parent, channel)
  if (message === null) {
    return
  }
  if (message.type === "load") {
    channel = message.channel
    editor ??= createEmailEditor(document.getElementById("root") ?? document.body, {
      onChange: (html) => {
        post({ type: "change", html })
      },
      onFormats: (formats) => {
        post({ type: "formats", formats })
      },
      onHeight: (px) => {
        post({ type: "height", px })
      },
    })
    editor.load(message.html, message.placeholders)
    editor.setReadOnly(message.readOnly)
  } else if (message.type === "readOnly") {
    editor?.setReadOnly(message.value)
  } else if (message.type === "placeholders") {
    editor?.setColumns(message.columns)
  } else if (message.type === "insertPlaceholder") {
    editor?.insertPlaceholder(message.column)
  } else {
    editor?.command(message.command)
  }
})

window.parent.postMessage({ type: "ready" }, "*")
