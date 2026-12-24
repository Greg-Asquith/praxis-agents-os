// apps/api/services/artifacts/widget_kit/scripts/35-data.js

// A little longer than the app's own request can take.
const DATA_TIMEOUT_MS = 35_000
const DATA_STATE_TEXT = {
  loading: "Loading…",
  empty: "No data yet.",
  failed: "This widget's data couldn't load.",
}
const dataRequests = new Map()

// Draws the data an agent saved under a key. render gets the data and when it was saved.
// It doesn't run while nothing has been saved.
app.onData = (key, render) => {
  const id = String(dataRequests.size + 1)
  dataRequests.set(id, { render, state: "loading" })
  // Waits for the app's port, so the time limit starts when the app can answer.
  app.ready(() => {
    send({ type: "data.get", id, key: String(key) })
    setTimeout(() => {
      if (dataRequests.get(id).state === "loading") setDataState(id, "failed")
    }, DATA_TIMEOUT_MS)
    showDataState()
  })
}

// An answer that arrives after the time limit still draws.
function takeData({ data, id, saved_at: savedAt, status }) {
  const request = dataRequests.get(id)
  if (!request || !["loading", "failed"].includes(request.state)) return
  if (status !== "ok") return setDataState(id, "failed")
  if (data === null) return setDataState(id, "empty")
  try {
    request.render(data, { savedAt })
    setDataState(id, "drawn")
  } catch (error) {
    console.error(error)
    setDataState(id, "failed")
  }
}

function setDataState(id, state) {
  dataRequests.get(id).state = state
  showDataState()
}

// Covers the widget until its data is drawn, so nobody reads a half-filled one.
function showDataState() {
  const states = [...dataRequests.values()].map((request) => request.state)
  const shown =
    ["failed", "loading"].find((state) => states.includes(state)) ||
    (states.every((state) => state === "empty") ? "empty" : null)
  document.querySelector(".pw-state")?.remove()
  // Not a div, because the stylesheet stretches a body's only div.
  if (shown) {
    document.body.append(
      app.el("aside", { class: `pw-state ${shown}`, role: "status" }, DATA_STATE_TEXT[shown])
    )
  }
}
