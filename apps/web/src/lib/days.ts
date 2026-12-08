// apps/web/src/lib/days.ts

// Calendar days as YYYY-MM-DD in the browser's time zone, both included.
export type DayRange = { from: string; to: string }

export function parseDay(day: string) {
  const [year = 0, month = 1, date = 1] = day.split("-").map(Number)
  return new Date(year, month - 1, date)
}

export function formatDay(date: Date) {
  const month = String(date.getMonth() + 1).padStart(2, "0")
  const day = String(date.getDate()).padStart(2, "0")
  return `${String(date.getFullYear())}-${month}-${day}`
}
