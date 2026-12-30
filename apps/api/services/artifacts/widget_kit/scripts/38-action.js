// apps/api/services/artifacts/widget_kit/scripts/38-action.js

// What each action takes, by key: [{ name, label, type, options, example }]. The app sends it
// with the first context.
let actionFields = {}
// The requests the app hasn't answered, by ID.
const actionRequests = new Map()
let actionCount = 0

// What the form says under its button for each way a change can end.
const ACTION_TEXT = {
  done: "Done.",
  cancelled: "",
  unavailable: "This isn't available right now.",
  limited: "You've reached today's limit for changes. Try again tomorrow.",
  failed: "That didn't go through.",
  unknown: "Check whether this went through before you try again.",
}

function takeAction(message) {
  const settle = actionRequests.get(message.id)
  if (!settle) return
  actionRequests.delete(message.id)
  settle(Object.hasOwn(ACTION_TEXT, message.status) ? message.status : "unknown")
}

// Asks the app to make one declared change, with a value for each of its inputs. Call it from
// something the person did, such as a click. The app refuses it otherwise. The app shows the
// person the real change, and nothing happens unless they approve it there. Resolves with one
// word: "done", "cancelled", "unavailable", "limited", "failed", or "unknown". After "unknown",
// the change may have been made, so don't offer to repeat it.
app.action = (key, values) =>
  new Promise((resolve) => {
    if (!FRAMED) {
      resolve("unavailable")
      return
    }
    actionCount += 1
    const id = `action-${actionCount}`
    actionRequests.set(id, resolve)
    send({ type: "action.run", id, key: String(key), values: values || {} })
  })

// Draws a field for each input of an action, with a button that asks for the change. done gets
// the word app.action resolves with and the values. Set data-submit on target to name the button.
app.actionForm = (target, key, done) => {
  const node = element(target)
  if (!node) return null
  // Waits for the app, which says what each field takes.
  app.ready(() =>
    drawFields(node, actionFields[key] || [], "Continue", (values, note, settled) => {
      app.action(key, values).then((status) => {
        note.textContent = ACTION_TEXT[status]
        settled()
        if (typeof done === "function") done(status, values)
      })
    })
  )
  return node
}
