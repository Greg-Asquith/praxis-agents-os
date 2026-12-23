// apps/api/services/artifacts/widget_kit/scripts/50-charts.js

const MAX_PARTS = 5
// Past this many bars, a name under each has no room to be read.
const MAX_BAR_LABELS = 8
const TONES = ["success", "warning", "destructive", "primary"]

function svg(tag, attributes, title) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag)
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, String(value))
  if (title) node.append(svg("title", {}))
  if (title) node.lastChild.textContent = title
  return node
}

function chartRoot(target, width, height, label) {
  const node = element(target)
  if (!node) return null
  const root = svg("svg", {
    viewBox: `0 0 ${width} ${height}`,
    preserveAspectRatio: "none",
    role: "img",
    "aria-label": label,
  })
  node.classList.add("pw-chart")
  node.replaceChildren(root)
  return root
}

function colour(tone, index = 0) {
  return TONES.includes(tone) ? `var(--${tone})` : `var(--chart-${index + 1})`
}

function chartItems(items) {
  return (items || [])
    .map((item) => ({ label: String(item.label), value: finite(item.value), tone: item.tone }))
    .filter((item) => item.value !== null)
}

function describe(item) {
  return `${item.label}: ${app.format.number(item.value)}`
}

app.chart = {
  // A trend line. options: { label, tone, fill }. A missing value keeps its place in time.
  sparkline: (target, values, { label, tone, fill = true } = {}) => {
    const all = (values || []).map(finite)
    const points = all.flatMap((value, index) => (value === null ? [] : [{ index, value }]))
    const root = chartRoot(target, 100, 32, label || `Trend of ${points.length} values`)
    if (!root || points.length === 0) return root
    const stroke = colour(tone)
    if (points.length === 1) {
      root.setAttribute("preserveAspectRatio", "xMidYMid meet")
      root.append(svg("circle", { cx: 50, cy: 16, r: 2, fill: stroke }))
      return root
    }
    const low = Math.min(...points.map((point) => point.value))
    const high = Math.max(...points.map((point) => point.value))
    const x = (point) => ((point.index / (all.length - 1)) * 100).toFixed(2)
    // A flat series runs through the middle, so it doesn't look like a low.
    const y = (point) =>
      (high === low ? 16 : 30 - ((point.value - low) / (high - low)) * 28).toFixed(2)
    const line = `M${points.map((point) => `${x(point)} ${y(point)}`).join(" L")}`
    if (fill) {
      const area = `${line} L${x(points.at(-1))} 32 L${x(points[0])} 32 Z`
      root.append(svg("path", { d: area, fill: stroke, opacity: 0.12 }))
    }
    root.append(
      svg("path", {
        d: line,
        fill: "none",
        stroke,
        "stroke-width": 2,
        "stroke-linejoin": "round",
        "stroke-linecap": "round",
        "vector-effect": "non-scaling-stroke",
      })
    )
    return root
  },
  // Vertical bars for [{ label, value, tone? }], in one colour, named below when there are
  // 8 or fewer. options: { label }.
  bars: (target, items, { label } = {}) => {
    const bars = chartItems(items)
    const root = chartRoot(target, 100, 40, label || bars.map(describe).join(", "))
    if (!root || bars.length === 0) return root
    // Bars grow from zero, and negative values hang below it.
    const high = Math.max(0, ...bars.map((bar) => bar.value))
    const low = Math.min(0, ...bars.map((bar) => bar.value))
    const scale = 40 / (high - low || 1)
    const slot = 100 / bars.length
    bars.forEach((bar, index) => {
      root.append(
        svg(
          "rect",
          {
            x: ((index + 0.15) * slot).toFixed(2),
            y: ((high - Math.max(bar.value, 0)) * scale).toFixed(2),
            width: (slot * 0.7).toFixed(2),
            height: (Math.abs(bar.value) * scale).toFixed(2),
            fill: colour(bar.tone),
          },
          describe(bar)
        )
      )
    })
    if (bars.length <= MAX_BAR_LABELS) {
      // Outside the drawing, which stretches to fit and would stretch the letters too.
      const names = bars.map((bar) => app.el("span", {}, bar.label))
      root.after(app.el("div", { class: "pw-chart-labels", "aria-hidden": "true" }, names))
    }
    return root
  },
  // A ring for [{ label, value, tone? }]. Past 5 parts, the fifth is the rest added together.
  donut: (target, items, { label } = {}) => {
    const all = chartItems(items).filter((item) => item.value > 0)
    const parts = all.length > MAX_PARTS ? all.slice(0, MAX_PARTS - 1) : all
    const sum = (list) => list.reduce((total, item) => total + item.value, 0)
    if (all.length > MAX_PARTS) {
      parts.push({ label: "Other", value: sum(all.slice(MAX_PARTS - 1)) })
    }
    const root = chartRoot(target, 42, 42, label || parts.map(describe).join(", "))
    if (!root) return root
    root.setAttribute("preserveAspectRatio", "xMidYMid meet")
    // A radius of 15.915 makes the circumference 100, so a dash length is a percentage.
    const ring = { cx: 21, cy: 21, r: 15.915, fill: "none", "stroke-width": 6 }
    if (parts.length === 0) root.append(svg("circle", { ...ring, stroke: "var(--muted)" }))
    const gap = parts.length > 1 ? 1 : 0
    const total = sum(parts)
    let offset = 25
    parts.forEach((part, index) => {
      const share = (part.value / total) * 100
      const dash = Math.max(share - gap, 0.5)
      root.append(
        svg(
          "circle",
          {
            ...ring,
            stroke: colour(part.tone, index),
            "stroke-dasharray": `${dash.toFixed(3)} ${(100 - dash).toFixed(3)}`,
            "stroke-dashoffset": offset.toFixed(3),
          },
          describe(part)
        )
      )
      offset -= share
    })
    return root
  },
}
