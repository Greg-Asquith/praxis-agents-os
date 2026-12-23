// apps/api/services/artifacts/widget_kit/scripts/60-start.js

let parsed = false

function start() {
  if (started || !parsed || !contextReceived) return
  readyCallbacks.forEach(runCallback)
  started = true
  if (failed) {
    document.body.replaceChildren(
      app.el("div", { class: "pw-error" }, "This widget couldn't load.")
    )
  }
}

document.addEventListener("DOMContentLoaded", () => {
  parsed = true
  if (app.size) document.body.dataset.size = app.size
  else app.size = document.body.dataset.size
  start()
})

window.app = app
