// apps/api/services/artifacts/widget_kit/scripts/60-start.js

let parsed = false

function start() {
  if (started || !parsed || !contextReceived) return
  // Also runs a callback that another one adds, which forEach would skip.
  for (const callback of readyCallbacks) runCallback(callback)
  started = true
  if (failed && !ARTIFACT) {
    document.body.replaceChildren(
      app.el("div", { class: "pw-error" }, "This widget couldn't load.")
    )
  }
}

document.addEventListener("DOMContentLoaded", () => {
  parsed = true
  if (app.size) document.body.dataset.size = app.size
  else app.size = document.body.dataset.size
  if (ARTIFACT && FRAMED) showDataState()
  // Opened outside the app, an Artifact has nobody to ask for data.
  else if (ARTIFACT) [...dataRequests.keys()].forEach((id) => setDataState(id, "failed", NO_APP_TEXT))
  start()
})

window.app = app
