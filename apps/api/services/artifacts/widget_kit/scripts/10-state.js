// apps/api/services/artifacts/widget_kit/scripts/10-state.js

// The kit's parts share one function scope and run in filename order, before any other script.
const SIZES = ["small", "wide", "large"]
// The server marks the script it adds to an HTML Artifact, which is a whole page with its own
// layout. Everything else is a widget.
const ARTIFACT = document.currentScript?.dataset.kind === "artifact"
const FRAMED = window.parent !== window
// A little longer than the app takes to answer a frame.
const CONTEXT_WAIT_MS = 1_500

// The public helpers. Stored widgets depend on these names, so never rename or remove one.
const app = {
  size: null,
  theme: "light",
  locale: undefined,
  timeZone: undefined,
}

const readyCallbacks = []
const contextCallbacks = []
let started = false
let failed = false

// A failure before the first draw replaces a widget. A later one leaves what is on screen, and
// so does any failure in an Artifact, which has more on it than the part that failed.
function reportError(error) {
  console.error(error)
  if (!started) failed = true
}

function runCallback(callback) {
  try {
    callback(app)
  } catch (error) {
    reportError(error)
  }
}

window.addEventListener("error", (event) => reportError(event.error || event.message))

// Runs once the page is parsed and the app has sent the person's theme, size, and locale.
app.ready = (callback) => {
  if (started) runCallback(callback)
  else readyCallbacks.push(callback)
}

// Runs each time the theme, size, or locale changes after the first draw.
app.onContext = (callback) => {
  contextCallbacks.push(callback)
}

function element(target) {
  return typeof target === "string" ? document.querySelector(target) : target
}
