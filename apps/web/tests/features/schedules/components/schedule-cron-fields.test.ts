// apps/web/tests/features/schedules/components/schedule-cron-fields.test.ts

import type * as ReactModule from "react"
import { isValidElement, type ReactElement, type ReactNode } from "react"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { Select } from "@/components/ui/select"
import { ScheduleCronAdvancedBuilder } from "@/features/schedules/components/schedule-cron-advanced-builder"
import { ScheduleCronFields } from "@/features/schedules/components/schedule-cron-fields"
import type { AdvancedCronValues } from "@/features/schedules/components/schedule-cron-model"

const state = vi.hoisted(() => ({
  cronExpression: "",
  cursor: 0,
  slots: [] as unknown[],
}))

vi.mock("react", async (importOriginal) => ({
  ...(await importOriginal<typeof ReactModule>()),
  useState: (initial: unknown) => {
    const index = state.cursor++
    if (state.slots.length <= index) {
      state.slots[index] = typeof initial === "function" ? (initial as () => unknown)() : initial
    }
    return [
      state.slots[index],
      (value: unknown) => {
        state.slots[index] = value
      },
    ]
  },
}))

function render() {
  state.cursor = 0
  return ScheduleCronFields({
    cronExpression: state.cronExpression,
    error: undefined,
    setField: (field, value) => {
      if (field === "cronExpression" && typeof value === "string") state.cronExpression = value
    },
  })
}

function elements(node: ReactNode): ReactElement<Record<string, unknown>>[] {
  if (Array.isArray(node)) return node.flatMap((child: ReactNode) => elements(child))
  if (!isValidElement<Record<string, unknown>>(node)) return []
  return [node, ...elements(node.props["children"] as ReactNode)]
}

function find(node: ReactNode, type: unknown) {
  return elements(node).find((item) => item.type === type)?.props
}

function choosePattern(value: string) {
  ;(find(render(), Select)?.["onValueChange"] as (value: string) => void)(value)
}

function editBuilder(change: Partial<AdvancedCronValues>) {
  const builder = find(render(), ScheduleCronAdvancedBuilder)
  const value = builder?.["value"] as AdvancedCronValues
  ;(builder?.["onChange"] as (value: AdvancedCronValues) => void)({ ...value, ...change })
}

beforeEach(() => {
  state.slots = []
})

describe("schedule cron pattern fields", () => {
  it("keeps custom mode open when the custom days and time match a preset", () => {
    state.cronExpression = "0 9 * * 1"
    choosePattern("advanced")
    expect(find(render(), Select)?.["value"]).toBe("advanced")

    editBuilder({ days: ["0", "1", "2", "3", "4", "5", "6"], hour: "8" })
    expect(state.cronExpression).toBe("0 8 * * *")
    expect(find(render(), ScheduleCronAdvancedBuilder)).toBeDefined()
  })

  it("keeps an invalid time as typed and leaves the schedule empty", () => {
    state.cronExpression = "0 9 * * 1-5"
    choosePattern("advanced")
    editBuilder({ hour: "" })

    expect(state.cronExpression).toBe("")
    const tree = render()
    expect(find(tree, Select)?.["value"]).toBe("advanced")
    expect((find(tree, ScheduleCronAdvancedBuilder)?.["value"] as AdvancedCronValues).hour).toBe("")
  })

  it("restores a saved custom schedule after choosing another pattern", () => {
    state.cronExpression = "30 6 1,15 * *"
    choosePattern("0 8 * * *")
    choosePattern("custom")
    expect(state.cronExpression).toBe("30 6 1,15 * *")
  })
})
