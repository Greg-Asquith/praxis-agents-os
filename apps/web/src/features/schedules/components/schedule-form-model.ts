// apps/web/src/features/schedules/components/schedule-form-model.ts

import type {
  AgentSchedule,
  ScheduleExecutionParams,
  ScheduleCreateRequest,
  SchedulePreviewRequest,
  ScheduleType,
  ScheduleUpdateRequest,
} from "@/features/schedules/types"
import type { ActiveContextTargets, DefaultContextRead } from "@/features/integrations/types"
import { activeContextTargetsKey } from "@/features/integrations/active-context"
import type { FormValidationEntry } from "@/lib/forms"

export const DEFAULT_CRON_EXPRESSION = "0 9 * * 1-5"
export const MAX_SCHEDULE_BUDGET = Number.MAX_SAFE_INTEGER
const DATE_TIME_LOCAL_PATTERN = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/
const dateTimeFormatters = new Map<string, Intl.DateTimeFormat>()

type DateTimeLocalParts = {
  day: number
  hour: number
  minute: number
  month: number
  second: number
  year: number
}

type ScheduleTimingPayload = Omit<SchedulePreviewRequest, "preview_count">

export type ScheduleFormState = {
  activeContext: ActiveContextTargets | null
  agentId: string
  brandKitId: string | null
  completionCriteria: string
  completionReportRequired: boolean
  maxRequests: string
  maxTotalTokens: string
  cronExpression: string
  defaultPrompt: string
  executionParams: ScheduleExecutionParams | null
  externalWritesAllowed: boolean
  intervalMinutes: string
  isActive: boolean
  name: string
  runOnceAt: string
  scheduleType: ScheduleType
  timezone: string
}

export type ScheduleFormValidationEntry = FormValidationEntry

export type ScheduleFormFieldSetter = <K extends keyof ScheduleFormState>(
  field: K,
  value: ScheduleFormState[K]
) => void

export function initialScheduleFormState(schedule: AgentSchedule | null): ScheduleFormState {
  return {
    activeContext: schedule?.active_context ?? null,
    agentId: schedule?.agent_id ?? "",
    brandKitId: schedule?.brand_kit_id ?? null,
    completionCriteria: scheduleCompletionCriteria(schedule?.execution_params).join("\n"),
    completionReportRequired: schedule?.execution_params?.completion_contract?.required === true,
    maxRequests: scheduleBudgetValue(schedule?.execution_params?.completion_contract?.max_requests),
    maxTotalTokens: scheduleBudgetValue(
      schedule?.execution_params?.completion_contract?.max_total_tokens
    ),
    cronExpression: schedule?.cron_expression ?? DEFAULT_CRON_EXPRESSION,
    defaultPrompt: schedule?.default_prompt ?? "",
    executionParams: schedule?.execution_params ?? null,
    externalWritesAllowed: scheduleSideEffectPolicy(schedule?.execution_params) === "allow",
    intervalMinutes: schedule?.interval_minutes ? String(schedule.interval_minutes) : "60",
    isActive: schedule?.is_active ?? true,
    name: schedule?.name ?? "",
    runOnceAt: schedule?.run_once_at
      ? toDateTimeLocalValue(schedule.run_once_at, schedule.timezone)
      : "",
    scheduleType: schedule?.schedule_type ?? "cron",
    timezone: schedule?.timezone ?? "UTC",
  }
}

/** Returns the state with the chosen agent's default context in place of its own. */
export function withDefaultActiveContext(
  state: ScheduleFormState,
  defaultContext: DefaultContextRead | undefined
): ScheduleFormState {
  const targets = defaultContext?.resolved.targets ?? []
  return { ...state, activeContext: targets.length > 0 ? { targets } : null }
}

export function validateScheduleFormState(state: ScheduleFormState): ScheduleFormValidationEntry[] {
  const entries: ScheduleFormValidationEntry[] = []

  if (!state.name.trim()) {
    entries.push({
      fieldId: "schedule-name",
      label: "Name",
      message: "Name is required.",
    })
  } else if (state.name.trim().length > 255) {
    entries.push({
      fieldId: "schedule-name",
      label: "Name",
      message: "Name must be 255 characters or fewer.",
    })
  }

  if (!state.agentId) {
    entries.push({
      fieldId: "schedule-agent",
      label: "Agent",
      message: "Choose the agent this schedule should run.",
    })
  }

  if (!state.defaultPrompt.trim()) {
    entries.push({
      fieldId: "schedule-prompt",
      label: "Prompt",
      message: "Prompt is required.",
    })
  }

  if (state.completionReportRequired) {
    const criteria = parseCompletionCriteria(state.completionCriteria)
    if (criteria.length === 0) {
      entries.push({
        fieldId: "schedule-completion-criteria",
        label: "Completion checks",
        message: "Add at least one completion check.",
      })
    } else if (criteria.length > 20) {
      entries.push({
        fieldId: "schedule-completion-criteria",
        label: "Completion checks",
        message: "Use 20 completion checks or fewer.",
      })
    } else if (criteria.some((criterion) => criterion.length > 500)) {
      entries.push({
        fieldId: "schedule-completion-criteria",
        label: "Completion checks",
        message: "Each completion check must be 500 characters or fewer.",
      })
    }
  }

  for (const budget of [
    { fieldId: "schedule-max-requests", label: "Request budget", value: state.maxRequests },
    {
      fieldId: "schedule-max-total-tokens",
      label: "Token budget",
      value: state.maxTotalTokens,
    },
  ]) {
    if (budget.value.trim() && parseOptionalBudget(budget.value) === null) {
      entries.push({
        fieldId: budget.fieldId,
        label: budget.label,
        message: `${budget.label} must be a whole number between 1 and ${MAX_SCHEDULE_BUDGET.toLocaleString()}.`,
      })
    }
  }

  if (!state.timezone.trim()) {
    entries.push({
      fieldId: "schedule-timezone",
      label: "Timezone",
      message: "Timezone is required.",
    })
  }

  if (state.scheduleType === "cron" && !state.cronExpression.trim()) {
    entries.push({
      fieldId: "schedule-cron",
      label: "Schedule pattern",
      message: "Choose a valid day and time.",
    })
  }

  if (state.scheduleType === "interval") {
    const parsedInterval = parseIntervalMinutes(state.intervalMinutes)
    if (typeof parsedInterval === "string") {
      entries.push({
        fieldId: "schedule-interval",
        label: "Interval",
        message: parsedInterval,
      })
    }
  }

  if (state.scheduleType === "once") {
    if (!state.runOnceAt) {
      entries.push({
        fieldId: "schedule-once",
        label: "Run once at",
        message: "Run once time is required.",
      })
    } else {
      const runOnceAt = toIsoDateTimeInTimeZone(state.runOnceAt, state.timezone.trim() || "UTC")
      if (!runOnceAt) {
        entries.push({
          fieldId: "schedule-once",
          label: "Run once at",
          message: "Run once time is invalid.",
        })
      } else if (new Date(runOnceAt) <= new Date()) {
        entries.push({
          fieldId: "schedule-once",
          label: "Run once at",
          message: "Choose a future time.",
        })
      }
    }
  }

  return entries
}

export function buildSchedulePreviewPayload(
  state: ScheduleFormState
): SchedulePreviewRequest | null {
  const timingPayload = buildScheduleTimingPayload(state)
  if (typeof timingPayload === "string") {
    return null
  }

  return {
    ...timingPayload,
    preview_count: 5,
  }
}

export function buildSchedulePayload(
  state: ScheduleFormState,
  mode: "create"
): ScheduleCreateRequest | string
export function buildSchedulePayload(
  state: ScheduleFormState,
  mode: "edit",
  initialState: ScheduleFormState
): ScheduleUpdateRequest | string
export function buildSchedulePayload(
  state: ScheduleFormState,
  mode: "create" | "edit",
  initialState?: ScheduleFormState
): ScheduleCreateRequest | ScheduleUpdateRequest | string {
  const validationEntry = validateScheduleFormState(state)[0]
  if (validationEntry) {
    return validationEntry.message
  }

  const timingPayload = buildScheduleTimingPayload(state)
  if (typeof timingPayload === "string") {
    return timingPayload
  }

  const basePayload = {
    ...timingPayload,
    default_prompt: state.defaultPrompt.trim(),
    execution_params: buildExecutionParams(state),
    is_active: state.isActive,
    name: state.name.trim(),
  }

  if (mode === "create") {
    return {
      ...basePayload,
      active_context: state.activeContext,
      agent_id: state.agentId,
      brand_kit_id: state.brandKitId,
    }
  }

  if (!initialState) {
    throw new Error("Initial schedule state is required when building an update payload")
  }

  const activeContextChanged =
    activeContextTargetsKey(state.activeContext?.targets ?? []) !==
    activeContextTargetsKey(initialState.activeContext?.targets ?? [])

  return {
    ...basePayload,
    ...(activeContextChanged ? { active_context: state.activeContext } : {}),
    ...(state.brandKitId !== initialState.brandKitId ? { brand_kit_id: state.brandKitId } : {}),
  }
}

export function isScheduleFormDirty(current: ScheduleFormState, initial: ScheduleFormState) {
  return (
    activeContextTargetsKey(current.activeContext?.targets ?? []) !==
      activeContextTargetsKey(initial.activeContext?.targets ?? []) ||
    current.agentId !== initial.agentId ||
    current.brandKitId !== initial.brandKitId ||
    current.completionCriteria !== initial.completionCriteria ||
    current.completionReportRequired !== initial.completionReportRequired ||
    current.cronExpression !== initial.cronExpression ||
    current.defaultPrompt !== initial.defaultPrompt ||
    current.externalWritesAllowed !== initial.externalWritesAllowed ||
    current.intervalMinutes !== initial.intervalMinutes ||
    current.isActive !== initial.isActive ||
    current.maxRequests !== initial.maxRequests ||
    current.maxTotalTokens !== initial.maxTotalTokens ||
    current.name !== initial.name ||
    current.runOnceAt !== initial.runOnceAt ||
    current.scheduleType !== initial.scheduleType ||
    current.timezone !== initial.timezone
  )
}

function buildExecutionParams(state: ScheduleFormState): ScheduleExecutionParams | null {
  const existingPolicy = scheduleSideEffectPolicy(state.executionParams)
  const params: ScheduleExecutionParams = {
    ...(state.executionParams ?? {}),
  }
  const envelope = {
    ...(state.executionParams?.envelope ?? {}),
  }
  const existingContract = state.executionParams?.completion_contract
  const contractExtensions = Object.fromEntries(
    Object.entries(existingContract ?? {}).filter(
      ([key]) =>
        key !== "required" &&
        key !== "criteria" &&
        key !== "max_requests" &&
        key !== "max_total_tokens"
    )
  )
  const maxRequests = parseOptionalBudget(state.maxRequests)
  const maxTotalTokens = parseOptionalBudget(state.maxTotalTokens)
  if (
    state.completionReportRequired ||
    maxRequests !== undefined ||
    maxTotalTokens !== undefined ||
    Object.keys(contractExtensions).length > 0
  ) {
    params.completion_contract = {
      ...contractExtensions,
      required: state.completionReportRequired,
      criteria: state.completionReportRequired
        ? parseCompletionCriteria(state.completionCriteria)
        : [],
      ...(typeof maxRequests === "number" ? { max_requests: maxRequests } : {}),
      ...(typeof maxTotalTokens === "number" ? { max_total_tokens: maxTotalTokens } : {}),
    }
  } else {
    delete params.completion_contract
  }

  if (state.externalWritesAllowed) {
    envelope.side_effect_policy = "allow"
  } else if (existingPolicy === "allow") {
    delete envelope.side_effect_policy
  }

  if (Object.keys(envelope).length > 0) {
    params.envelope = envelope
  } else {
    delete params.envelope
  }

  return Object.keys(params).length > 0 ? params : null
}

function scheduleSideEffectPolicy(executionParams: ScheduleExecutionParams | null | undefined) {
  return executionParams?.envelope?.side_effect_policy
}

function scheduleCompletionCriteria(
  executionParams: ScheduleExecutionParams | null | undefined
): string[] {
  const criteria = executionParams?.completion_contract?.criteria
  return Array.isArray(criteria)
    ? criteria.filter((value): value is string => typeof value === "string")
    : []
}

function parseCompletionCriteria(value: string): string[] {
  return value
    .split("\n")
    .map((criterion) => criterion.trim())
    .filter(Boolean)
}

function scheduleBudgetValue(value: unknown): string {
  return typeof value === "number" && isScheduleBudget(value) ? String(value) : ""
}

function parseOptionalBudget(value: string): number | null | undefined {
  const normalized = value.trim()
  if (!normalized) {
    return undefined
  }
  const parsed = Number(normalized)
  return isScheduleBudget(parsed) ? parsed : null
}

function isScheduleBudget(value: number): boolean {
  return Number.isSafeInteger(value) && value >= 1 && value <= MAX_SCHEDULE_BUDGET
}

function buildScheduleTimingPayload(state: ScheduleFormState): ScheduleTimingPayload | string {
  const timezone = state.timezone.trim()
  if (!timezone) {
    return "Timezone is required."
  }

  if (state.scheduleType === "cron") {
    const cronExpression = state.cronExpression.trim()
    if (!cronExpression) {
      return "Choose a valid day and time."
    }
    return {
      schedule_type: "cron",
      cron_expression: cronExpression,
      interval_minutes: null,
      run_once_at: null,
      timezone,
    }
  }

  if (state.scheduleType === "interval") {
    const parsedInterval = parseIntervalMinutes(state.intervalMinutes)
    if (typeof parsedInterval === "string") {
      return parsedInterval
    }

    return {
      schedule_type: "interval",
      cron_expression: null,
      interval_minutes: parsedInterval,
      run_once_at: null,
      timezone,
    }
  }

  const runOnceAt = toIsoDateTimeInTimeZone(state.runOnceAt, timezone)
  if (!runOnceAt) {
    return "Run once time is invalid."
  }

  return {
    schedule_type: "once",
    cron_expression: null,
    interval_minutes: null,
    run_once_at: runOnceAt,
    timezone,
  }
}

function parseIntervalMinutes(rawValue: string): number | string {
  const value = rawValue.trim()
  if (!value) {
    return "Interval is required."
  }

  const parsed = Number(value)
  if (!Number.isInteger(parsed) || parsed < 1) {
    return "Interval must be a whole number of at least 1 minute."
  }

  return parsed
}

function toIsoDateTimeInTimeZone(value: string, timezone: string) {
  const parts = parseDateTimeLocalParts(value)
  if (!parts) {
    return null
  }

  let guess = Date.UTC(
    parts.year,
    parts.month - 1,
    parts.day,
    parts.hour,
    parts.minute,
    parts.second
  )

  for (let index = 0; index < 4; index += 1) {
    const zonedParts = getDateTimePartsInTimeZone(new Date(guess), timezone)
    if (!zonedParts) {
      return null
    }

    const expectedWallTime = partsToUtcMilliseconds(parts)
    const actualWallTime = partsToUtcMilliseconds(zonedParts)
    const difference = expectedWallTime - actualWallTime
    if (difference === 0) {
      return new Date(guess).toISOString()
    }

    guess += difference
  }

  const finalParts = getDateTimePartsInTimeZone(new Date(guess), timezone)
  return finalParts && dateTimePartsEqual(parts, finalParts) ? new Date(guess).toISOString() : null
}

function parseDateTimeLocalParts(value: string): DateTimeLocalParts | null {
  const match = DATE_TIME_LOCAL_PATTERN.exec(value)
  if (!match) {
    return null
  }

  const parts = {
    year: Number(match[1]),
    month: Number(match[2]),
    day: Number(match[3]),
    hour: Number(match[4]),
    minute: Number(match[5]),
    second: Number(match[6] ?? "0"),
  }
  const normalizedDate = new Date(
    Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute, parts.second)
  )

  if (
    normalizedDate.getUTCFullYear() !== parts.year ||
    normalizedDate.getUTCMonth() !== parts.month - 1 ||
    normalizedDate.getUTCDate() !== parts.day ||
    normalizedDate.getUTCHours() !== parts.hour ||
    normalizedDate.getUTCMinutes() !== parts.minute ||
    normalizedDate.getUTCSeconds() !== parts.second
  ) {
    return null
  }

  return parts
}

function getDateTimePartsInTimeZone(date: Date, timezone: string): DateTimeLocalParts | null {
  try {
    const formatter = getDateTimeFormatter(timezone)
    const parts = Object.fromEntries(
      formatter
        .formatToParts(date)
        .filter((part) => part.type !== "literal")
        .map((part) => [part.type, part.value])
    )
    return {
      year: Number(parts["year"]),
      month: Number(parts["month"]),
      day: Number(parts["day"]),
      hour: Number(parts["hour"]),
      minute: Number(parts["minute"]),
      second: Number(parts["second"]),
    }
  } catch {
    return null
  }
}

function getDateTimeFormatter(timezone: string) {
  const cached = dateTimeFormatters.get(timezone)
  if (cached) {
    return cached
  }

  const formatter = new Intl.DateTimeFormat("en-US", {
    calendar: "iso8601",
    day: "2-digit",
    hour: "2-digit",
    hourCycle: "h23",
    minute: "2-digit",
    month: "2-digit",
    second: "2-digit",
    timeZone: timezone,
    year: "numeric",
  })
  dateTimeFormatters.set(timezone, formatter)
  return formatter
}

function partsToUtcMilliseconds(parts: DateTimeLocalParts) {
  return Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute, parts.second)
}

function dateTimePartsEqual(left: DateTimeLocalParts, right: DateTimeLocalParts) {
  return (
    left.year === right.year &&
    left.month === right.month &&
    left.day === right.day &&
    left.hour === right.hour &&
    left.minute === right.minute &&
    left.second === right.second
  )
}

function toDateTimeLocalValue(value: string, timezone: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return ""
  }

  const parts = getDateTimePartsInTimeZone(date, timezone)
  if (!parts) {
    return ""
  }

  return `${padDateTimePart(parts.year, 4)}-${padDateTimePart(parts.month)}-${padDateTimePart(
    parts.day
  )}T${padDateTimePart(parts.hour)}:${padDateTimePart(parts.minute)}`
}

function padDateTimePart(value: number, length = 2) {
  return String(value).padStart(length, "0")
}
