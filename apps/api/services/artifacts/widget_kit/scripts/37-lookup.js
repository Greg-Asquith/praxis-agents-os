// apps/api/services/artifacts/widget_kit/scripts/37-lookup.js

// What each source with inputs takes, by key: [{ name, label, type, options, example }]. The
// app sends it with the first context.
let lookupFields = {}
// The request on show for each key, so the answer to an earlier one is never drawn.
const lookupIds = new Map()
let lookupCount = 0

function runLookup(key, values, render, target, settled) {
  const earlier = lookupIds.get(key)
  if (earlier) {
    setDataState(earlier, "drawn")
    dataRequests.get(earlier).settled?.()
    dataRequests.delete(earlier)
  }
  lookupCount += 1
  const id = `lookup-${lookupCount}`
  lookupIds.set(key, id)
  dataRequests.set(id, { key, render, state: "loading", target, settled })
  if (!FRAMED) {
    setDataState(id, "failed", NO_APP_TEXT)
    settled?.()
    return
  }
  send({ type: "data.get", id, key, values })
  setTimeout(() => {
    if (dataRequests.get(id)?.state !== "loading") return
    setDataState(id, "failed")
    settled?.()
  }, DATA_TIMEOUT_MS)
  showDataState()
}

// Reads a source that takes inputs, with one value for each input, and draws it as app.onData
// does: render gets the data, and target is the section it fills. Call it from something the
// person did, such as a click on a row. The app refuses it otherwise. Nothing is saved, and a
// later lookup of the same key replaces this one.
app.lookup = (key, values, render, target) => {
  runLookup(String(key), values || {}, render, target)
}

// Turns a value written for code, such as ON_HOLD, into words. Any other value is shown as it is,
// and so is a short one, which is more often a code such as USD.
function choiceLabel(value) {
  if (!/^[A-Z0-9_]+$/.test(value) || (value.length <= 4 && !value.includes("_"))) return value
  const words = value.replaceAll("_", " ").toLowerCase()
  return words.charAt(0).toUpperCase() + words.slice(1)
}

function fieldControl(field) {
  if (field.type === "choice") {
    return app.el(
      "select",
      {},
      field.options.map((value) => app.el("option", { value }, choiceLabel(value)))
    )
  }
  const type = { yes_no: "checkbox", date: "date", text: "text" }[field.type] || "number"
  const control = app.el("input", { type })
  if (type === "number") control.step = field.type === "whole_number" ? "1" : "any"
  if (type === "text" || type === "number") control.placeholder = String(field.example ?? "")
  return control
}

// The value a control holds, in the field's own type. undefined when it is empty or wrong.
function fieldValue(field, control) {
  if (field.type === "yes_no") return control.checked
  const text = control.value.trim()
  if (text === "") return undefined
  if (field.type !== "number" && field.type !== "whole_number") return text
  const number = Number(text)
  if (!Number.isFinite(number) || (field.type === "whole_number" && !Number.isInteger(number))) {
    return undefined
  }
  return number
}

// Draws a field for each input, a button, and a line for a message. run gets the values in each
// field's own type, the line, and a function to call when the button can be used again.
function drawFields(node, fields, buttonLabel, run) {
  const controls = fields.map(fieldControl)
  const button = app.el(
    "button",
    { type: "button", class: "pw-button primary" },
    node.dataset.submit || buttonLabel
  )
  const note = app.el("p", { class: "pw-form-note", role: "status" })
  node.classList.add("pw-form")
  node.setAttribute("role", "group")
  node.replaceChildren(
    ...fields.map((field, index) => {
      const words = app.el("span", {}, field.label)
      return field.type === "yes_no"
        ? app.el("label", { class: "pw-field check" }, [controls[index], words])
        : app.el("label", { class: "pw-field" }, [words, controls[index]])
    }),
    button,
    note
  )
  const submit = () => {
    if (button.disabled) return
    const values = {}
    for (const [index, field] of fields.entries()) {
      const value = fieldValue(field, controls[index])
      if (value === undefined) {
        note.textContent = `Enter ${field.label}.`
        controls[index].focus()
        return
      }
      values[field.name] = value
    }
    note.textContent = ""
    button.disabled = true
    run(values, note, () => {
      button.disabled = false
    })
  }
  button.addEventListener("click", submit)
  // The frame can't submit a form, so Enter is handled here.
  node.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && event.target instanceof HTMLInputElement) submit()
  })
}

// Draws a field for each input of a source, with a button that reads it. The app chooses each
// control from the input's type. render gets the data and { values }, and results is the section
// it fills, as in app.onData. Set data-submit on target to name the button.
app.form = (target, key, render, results) => {
  const node = element(target)
  if (!node) return null
  // Waits for the app, which says what each field takes.
  app.ready(() =>
    drawFields(node, lookupFields[key] || [], "Search", (values, _note, settled) => {
      const draw = (data, about) => render(data, { ...about, values })
      runLookup(String(key), values, draw, results, settled)
    })
  )
  return node
}
