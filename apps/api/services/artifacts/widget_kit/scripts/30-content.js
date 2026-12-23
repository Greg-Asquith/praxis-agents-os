// apps/api/services/artifacts/widget_kit/scripts/30-content.js

// Writes a value as text, never as markup.
app.text = (target, value) => {
  const node = element(target)
  if (node) node.textContent = String(value ?? "")
  return node
}

// Fills a container with one child per item. render returns text, or an element built
// with app.el; text is never read as markup.
app.list = (target, items, render = (item) => item) => {
  const node = element(target)
  if (!node) return null
  const tag = node.tagName === "UL" || node.tagName === "OL" ? "li" : "div"
  node.replaceChildren(
    ...(items || []).map((item, index) => {
      const child = render(item, index)
      return child instanceof Node ? child : app.el(tag, { class: "pw-list-item" }, child)
    })
  )
  return node
}

// Builds an element: app.el("li", { class: "pw-list-item" }, [name, app.el("span", {}, total)]).
app.el = (tag, attributes, children) => {
  const node = document.createElement(tag)
  for (const [name, value] of Object.entries(attributes || {})) {
    // No inline handlers, styles, or nested documents from data.
    if (/^on|^style$|^srcdoc$/i.test(name)) continue
    node.setAttribute(name, String(value))
  }
  node.append(
    ...[children ?? []].flat().map((child) => (child instanceof Node ? child : String(child)))
  )
  return node
}
