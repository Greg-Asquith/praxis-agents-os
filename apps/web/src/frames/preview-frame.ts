// apps/web/src/frames/preview-frame.ts

import { sanitizeEmailHtml } from "@/frames/email-sanitize"
import { keepLinksInert } from "@/frames/inert-links"
import { readParentMessage } from "@/lib/frame-messages"

// Entry for /preview-frame.html: an opaque-origin page that shows one email
// read-only and reports its height so the card can fit it.
const root = document.getElementById("root") ?? document.body
let channel: string | null = null

function postHeight() {
  if (channel !== null) {
    const px = Math.ceil(root.getBoundingClientRect().height)
    window.parent.postMessage({ type: "height", channel, px }, "*")
  }
}

new ResizeObserver(postHeight).observe(root)

keepLinksInert(root)

window.addEventListener("message", (event) => {
  const message = readParentMessage(event, window.parent, channel)
  if (message?.type === "load") {
    channel = message.channel
    root.innerHTML = sanitizeEmailHtml(message.html)
    postHeight()
  }
})

window.parent.postMessage({ type: "ready" }, "*")
