// apps/web/src/lib/guards.ts

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
}

export function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string")
}

// The strings in a list, or none when the value is not a list.
export function stringList(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : []
}

export function normalizeRecord(value: unknown): Record<string, unknown> | null {
  if (isRecord(value)) {
    return value
  }
  if (typeof value !== "string") {
    return null
  }
  try {
    const parsed: unknown = JSON.parse(value)
    return isRecord(parsed) ? parsed : null
  } catch {
    return null
  }
}

export function stringValue(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null
}

export function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0
}

export function optionalString(value: unknown): string | null {
  return typeof value === "string" ? value : null
}

export function isOneOf<T extends string>(values: ReadonlySet<T>, value: unknown): value is T {
  const candidates: ReadonlySet<string> = values
  return typeof value === "string" && candidates.has(value)
}

export function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 0
}

export function isPositiveInteger(value: unknown): value is number {
  return isNonNegativeInteger(value) && value > 0
}

export function isDateTimeString(value: unknown): value is string {
  return typeof value === "string" && !Number.isNaN(Date.parse(value))
}

export function isDateString(value: unknown): value is string {
  return (
    isDateTimeString(value) &&
    /^\d{4}-\d{2}-\d{2}$/.test(value) &&
    new Date(value).toISOString().slice(0, 10) === value
  )
}

export function isNullableString(value: unknown): value is string | null {
  return typeof value === "string" || value === null
}

export function parsePositiveDecimal(value: unknown): string | null {
  if (typeof value !== "string") {
    return null
  }
  const normalized = value.trim()
  const match = /^(\d+)(?:\.(\d+))?$/.exec(normalized)
  if (!match || (match[2]?.length ?? 0) > 6) {
    return null
  }
  const wholeDigits = match[1]
  if (!wholeDigits) {
    return null
  }
  const whole = BigInt(wholeDigits)
  const fraction = BigInt((match[2] ?? "").padEnd(6, "0"))
  const micros = whole * 1_000_000n + fraction
  return micros > 0n && micros <= 9_223_372_036_854_775_807n ? normalized : null
}

export function isNullableFiniteNumber(value: unknown): value is number | null {
  return value === null || (typeof value === "number" && Number.isFinite(value))
}

// Parses every item, or returns null when the value is not a list or any item fails.
export function parseList<T>(value: unknown, parse: (item: unknown) => T | null): T[] | null {
  if (!Array.isArray(value)) return null
  const items: T[] = []
  for (const item of value) {
    const parsed = parse(item)
    if (parsed === null) return null
    items.push(parsed)
  }
  return items
}
