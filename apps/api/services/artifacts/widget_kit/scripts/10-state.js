// apps/api/services/artifacts/widget_kit/scripts/10-state.js

// The kit's parts share one function scope and run in filename order, before any widget script.
const SIZES = ["small", "wide", "large"]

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

// A failure before the first draw replaces the widget. A later one leaves what is on screen.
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
