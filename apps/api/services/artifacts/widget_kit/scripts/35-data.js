// apps/api/services/artifacts/widget_kit/scripts/35-data.js

// A little longer than the app's own request can take.
const DATA_TIMEOUT_MS = 35_000
const DATA_STATE_TEXT = {
  loading: "Loading…",
  empty: "No data yet.",
  failed: ARTIFACT ? "This data couldn't load." : "This widget's data couldn't load.",
}
const NO_APP_TEXT = "Open this in the app to see its data."
const dataRequests = new Map()
// What each key can be switched between, and the choice on show, from the last answer drawn.
const dataChoices = new Map()
// The keys that switch together: { keys, asked, answers, aligned }. asked is null between switches.
const switchGroups = new Map()
const switches = new Map()

// Draws the data behind a key: a slot an agent saves to, or a source that reads an account.
// render gets the data and when it was saved. It runs again when the data is refreshed, so it
// must replace what it drew. It doesn't run while there is no data. In an Artifact, target is the
// section render fills: the kit shows that section's loading, empty, and failed states.
app.onData = (key, render, target) => {
  const id = String(dataRequests.size + 1)
  dataRequests.set(id, { key: String(key), render, state: "loading", target })
  // Waits for the app's port, so the time limit starts when the app can answer.
  app.ready(() => {
    send({ type: "data.get", id, key: String(key) })
    setTimeout(() => {
      if (dataRequests.get(id).state === "loading") setDataState(id, "failed")
    }, DATA_TIMEOUT_MS)
    showDataState()
  })
}

// Draws the choices of a source as a row of text buttons, and reads the one that is clicked.
// Given several keys, they switch together: nothing is drawn until every one has the new choice.
app.switch = (target, keys) => {
  const node = element(target)
  if (!node) return null
  const names = [keys].flat().map(String)
  const id = JSON.stringify(names)
  if (!switchGroups.has(id)) {
    switchGroups.set(id, { keys: names, asked: null, answers: new Map(), aligned: false })
  }
  node.classList.add("pw-switch")
  node.setAttribute("role", "group")
  switches.set(node, switchGroups.get(id))
  drawSwitches()
  return node
}

function shownChoice({ keys }) {
  return keys.map((key) => dataChoices.get(key)).find(Boolean)
}

function drawSwitches() {
  for (const [node, group] of switches) {
    const choice = shownChoice(group)
    if (!choice) continue
    node.setAttribute("aria-busy", String(group.asked !== null))
    if (choice.label) node.setAttribute("aria-label", choice.label)
    // Kept between answers, so the button that was clicked keeps the focus.
    if (node.childElementCount !== choice.options.length) {
      node.replaceChildren(
        ...choice.options.map(({ label, value }) => {
          const button = app.el("button", { type: "button" }, label)
          button.addEventListener("click", () => {
            if (value !== (group.asked ?? shownChoice(group).value)) askGroup(group, value)
          })
          return button
        })
      )
    }
    choice.options.forEach(({ value }, index) => {
      const pressed = value === (group.asked ?? choice.value)
      node.children[index].setAttribute("aria-pressed", String(pressed))
    })
  }
}

function groupRequests({ keys }) {
  return [...dataRequests].filter(([, request]) => keys.includes(request.key))
}

function askGroup(group, option) {
  Object.assign(group, { asked: option, answers: new Map(), aligned: true })
  drawSwitches()
  for (const [id, { key }] of groupRequests(group)) send({ type: "data.get", id, key, option })
}

// An answer that arrives after the time limit still draws, and so does a refreshed one.
function takeData(answer) {
  const request = dataRequests.get(answer.id)
  if (!request) return
  const group = [...switchGroups.values()].find(({ keys }) => keys.includes(request.key))
  if (group && group.asked !== null) {
    // Leaves out an answer to a choice the person has already moved on from.
    if (answer.option !== group.asked) return
    group.answers.set(answer.id, answer)
    if (group.answers.size === groupRequests(group).length) finishSwitch(group)
    return
  }
  const shown = dataChoices.get(request.key)
  if (shown && answer.option !== undefined && answer.option !== shown.value) return
  drawAnswer(answer)
  request.settled?.()
  if (group) alignGroup(group)
}

function finishSwitch(group) {
  const answers = [...group.answers.values()]
  const before = shownChoice(group).value
  group.asked = null
  if (answers.every(({ status }) => status === "ok")) {
    answers.forEach(drawAnswer)
  } else {
    for (const answer of answers) {
      const request = dataRequests.get(answer.id)
      // The app remembers a choice it answered, so it is asked again for the one still on show.
      if (answer.status === "ok" || request.state !== "drawn") {
        send({ type: "data.get", id: answer.id, key: request.key, option: before })
      }
      if (answer.status !== "ok") drawAnswer(answer)
    }
  }
  drawSwitches()
}

// A source added later starts on its own default, so it moves once to the choice of the first.
function alignGroup(group) {
  const choices = group.keys.map((key) => dataChoices.get(key))
  if (group.aligned || !choices.every(Boolean)) return
  group.aligned = true
  const [{ value }] = choices
  if (choices.some((choice) => choice.value !== value)) askGroup(group, value)
}

function drawAnswer(answer) {
  const request = dataRequests.get(answer.id)
  if (answer.status !== "ok") {
    // What is on screen stays there unless the person may no longer read it.
    if (request.state !== "drawn" || answer.refused) {
      setDataState(answer.id, "failed", answer.message)
    }
    return
  }
  if (answer.choice) dataChoices.set(request.key, answer.choice)
  drawSwitches()
  if (answer.data === null) return setDataState(answer.id, "empty")
  try {
    request.render(answer.data, { savedAt: answer.saved_at })
    setDataState(answer.id, "drawn")
  } catch (error) {
    console.error(error)
    setDataState(answer.id, "failed")
  }
}

function setDataState(id, state, message) {
  Object.assign(dataRequests.get(id), { state, message })
  showDataState()
}

const SECTION_STATE_ORDER = { drawn: 0, empty: 1, loading: 2, failed: 3 }

// An Artifact marks the section each key draws, and leaves the rest of the page alone.
function showSectionStates() {
  const sections = new Map()
  for (const request of dataRequests.values()) {
    const node = request.target ? element(request.target) : null
    if (!node) continue
    // Two keys can draw one section, which then shows the state that most needs saying.
    const shown = sections.get(node)
    if (!shown || SECTION_STATE_ORDER[request.state] > SECTION_STATE_ORDER[shown.state]) {
      sections.set(node, request)
    }
  }
  for (const [node, { message, state }] of sections) {
    node.querySelector(":scope > .pw-section-state")?.remove()
    node.classList.toggle("pw-covered", state !== "drawn")
    if (state !== "drawn") {
      node.append(
        app.el(
          "aside",
          { class: `pw-section-state ${state}`, role: "status" },
          message || DATA_STATE_TEXT[state]
        )
      )
    }
  }
}

// Covers the widget until its data is drawn, so nobody reads a half-filled one.
function showDataState() {
  if (ARTIFACT) return showSectionStates()
  const requests = [...dataRequests.values()]
  const covering =
    ["failed", "loading"]
      .map((state) => requests.find((request) => request.state === state))
      .find(Boolean) || (requests.every(({ state }) => state === "empty") ? requests[0] : null)
  document.querySelector(".pw-state")?.remove()
  // Not a div, because the stylesheet stretches a body's only div.
  if (covering) {
    const { message, state } = covering
    document.body.append(
      app.el(
        "aside",
        { class: `pw-state ${state}`, role: "status" },
        message || DATA_STATE_TEXT[state]
      )
    )
  }
}
