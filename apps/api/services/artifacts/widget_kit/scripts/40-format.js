// apps/api/services/artifacts/widget_kit/scripts/40-format.js

const NO_VALUE = "–"
const DAY_MS = 86_400_000

// The number a value holds, or null. Text from a data source counts when it is a plain number.
function finite(value) {
  const number = typeof value === "string" && value.trim() !== "" ? Number(value) : value
  return typeof number === "number" && Number.isFinite(number) ? number : null
}

function formatNumber(value, options) {
  const number = finite(value)
  return number === null ? NO_VALUE : new Intl.NumberFormat(app.locale, options).format(number)
}

function toDate(value) {
  if (value === null || value === undefined || value === "") return null
  const date = value instanceof Date ? value : new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}

// A calendar date ("2026-03-14") has no time zone, so it stays on that day everywhere.
function zoneFor(value) {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value) ? "UTC" : app.timeZone
}

function formatDate(value, options) {
  const date = toDate(value)
  if (!date) return NO_VALUE
  return new Intl.DateTimeFormat(app.locale, { timeZone: zoneFor(value), ...options }).format(date)
}

const RELATIVE_UNITS = [
  ["year", 31_536_000],
  ["month", 2_592_000],
  ["week", 604_800],
  ["day", 86_400],
  ["hour", 3_600],
  ["minute", 60],
  ["second", 1],
]

app.format = {
  number: (value, digits = 2) => formatNumber(value, { maximumFractionDigits: digits }),
  compact: (value) => formatNumber(value, { notation: "compact", maximumFractionDigits: 1 }),
  // With no currency the amount shows as a plain number, never in a guessed currency.
  money: (value, currency, digits) =>
    formatNumber(value, {
      ...(currency ? { style: "currency", currency } : {}),
      ...(digits === undefined
        ? {}
        : { minimumFractionDigits: digits, maximumFractionDigits: digits }),
    }),
  // Takes a ratio: 0.125 is 12.5%.
  percent: (value, digits = 1) =>
    formatNumber(value, { style: "percent", maximumFractionDigits: digits }),
  // style is "full", "long", "medium", or "short".
  date: (value, style = "medium") => formatDate(value, { dateStyle: style }),
  time: (value) => formatDate(value, { timeStyle: "short" }),
  relativeTime: (value, now = new Date()) => {
    const date = toDate(value)
    if (!date) return NO_VALUE
    const seconds = (date.getTime() - toDate(now).getTime()) / 1000
    const [unit, length] =
      RELATIVE_UNITS.find(([, each]) => Math.abs(seconds) >= each) ?? RELATIVE_UNITS.at(-1)
    const format = new Intl.RelativeTimeFormat(app.locale, { numeric: "auto" })
    return format.format(Math.round(seconds / length), unit)
  },
}

function dayNumber(date, timeZone) {
  const day = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(date)
  return Date.parse(`${day}T00:00:00Z`) / DAY_MS
}

// Whole days from today to a date, in the person's time zone. Negative once it has passed.
app.daysUntil = (value, now = new Date()) => {
  const date = toDate(value)
  return date && dayNumber(date, zoneFor(value)) - dayNumber(toDate(now), app.timeZone)
}
