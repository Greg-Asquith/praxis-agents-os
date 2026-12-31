// apps/api/services/artifacts/widget_kit/scripts/39-model.js

// The requests the app hasn't answered, by ID.
const modelRequests = new Map()
let modelCount = 0
// The app refuses longer text.
const MODEL_TEXT_MAX_LENGTH = 20000

// What to show in place of an answer for each way a request can end without one.
const MODEL_TEXT = {
  unavailable: "This isn't available right now.",
  limited: "You've reached today's limit for this. Try again tomorrow.",
  failed: "That didn't work. Try again in a few minutes.",
}

function takeModel(message) {
  const settle = modelRequests.get(message.id)
  if (!settle) return
  modelRequests.delete(message.id)
  if (message.status === "done" && typeof message.text === "string") {
    settle({ status: "done", text: message.text })
    return
  }
  const status = Object.hasOwn(MODEL_TEXT, message.status) ? message.status : "failed"
  settle({ status, text: MODEL_TEXT[status] })
}

// Asks the workspace's model to follow one declared request on the text given, such as the rows
// on show as JSON. Call it from something the person did, such as a click. The app refuses it
// otherwise, and passes on one request for each click. Resolves with { status, text } and never
// rejects. status is "done", "unavailable", "limited", or "failed". text is the answer in plain
// text, or a line that says why there is none, so it can always be shown with app.text.
app.model = (key, text) =>
  new Promise((resolve) => {
    if (!FRAMED) {
      resolve({ status: "unavailable", text: NO_APP_TEXT })
      return
    }
    const words = String(text ?? "")
    if (words.length > MODEL_TEXT_MAX_LENGTH) {
      resolve({ status: "failed", text: "There is too much here to send. Try with less." })
      return
    }
    modelCount += 1
    const id = `model-${modelCount}`
    modelRequests.set(id, resolve)
    send({ type: "model.run", id, key: String(key), text: words })
  })
