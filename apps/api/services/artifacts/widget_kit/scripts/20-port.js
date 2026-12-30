// apps/api/services/artifacts/widget_kit/scripts/20-port.js

let port = null
let contextReceived = false
const outbox = []

// Holds messages until the app hands over the port, so nothing sent early is lost.
function send(message) {
  if (port) port.postMessage(message)
  else outbox.push(message)
}

// An Artifact in the app stays hidden until the app's colours arrive, so it never shows without
// them. The time limit shows it anyway when the app doesn't answer.
if (ARTIFACT && FRAMED) {
  document.documentElement.classList.add("pw-wait")
  setTimeout(() => document.documentElement.classList.remove("pw-wait"), CONTEXT_WAIT_MS)
}

function applyContext(message) {
  document.documentElement.classList.remove("pw-wait")
  if (message.theme === "dark" || message.theme === "light") {
    app.theme = message.theme
    document.documentElement.dataset.theme = message.theme
  }
  if (SIZES.includes(message.size)) {
    app.size = message.size
    if (document.body) document.body.dataset.size = message.size
  }
  if (typeof message.locale === "string") app.locale = message.locale
  if (typeof message.timeZone === "string") app.timeZone = message.timeZone
  if (message.inputs) lookupFields = message.inputs
  if (message.actions) actionFields = message.actions
  for (const [name, value] of Object.entries(message.tokens || {})) {
    if (value) document.documentElement.style.setProperty(name, value)
  }
}

// The app's font arrives as bytes, because the frame can't load a file.
function addFont({ data, family, range, style, weight }) {
  document.fonts.add(new FontFace(family, data, { style, unicodeRange: range, weight }))
}

function onPortMessage(event) {
  const message = event.data
  if (message?.type === "font") addFont(message)
  if (message?.type === "data.result") takeData(message)
  if (message?.type === "action.result") takeAction(message)
  if (message?.type === "model.result") takeModel(message)
  if (!message || (message.type !== "init" && message.type !== "context")) return
  applyContext(message)
  contextReceived = true
  if (started) contextCallbacks.forEach(runCallback)
  else start()
}

window.addEventListener("message", (event) => {
  if (port || event.source !== window.parent || event.data?.type !== "app-frame-init") return
  if (!event.ports[0]) return
  port = event.ports[0]
  port.onmessage = onPortMessage
  outbox.splice(0).forEach((message) => port.postMessage(message))
})
// Sent before any other script runs, so the app's one port goes to this document.
if (FRAMED) window.parent.postMessage({ type: "app-frame-ready" }, "*")

// Every link and prompt goes through the app, which decides whether and how to open it.
document.addEventListener("click", (event) => {
  if (!(event.target instanceof Element) || event.defaultPrevented) return
  const prompt = event.target.closest("[data-ask]")
  if (prompt) {
    event.preventDefault()
    send({ type: "prompt.open", key: prompt.dataset.ask })
    return
  }
  const href = event.target.closest("a[href]")?.getAttribute("href")
  if (!href || href.startsWith("#")) return
  event.preventDefault()
  send({ type: "open_link", href })
})
