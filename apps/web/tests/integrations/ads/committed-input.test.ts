// apps/web/tests/integrations/ads/committed-input.test.ts
// @vitest-environment jsdom

import { act, createElement, useState } from "react"
import { createRoot } from "react-dom/client"
import { expect, it } from "vitest"

import { CommittedInput, type CommitOutcome } from "@/integrations/ads/components/committed-input"

// A budget cap field: the request takes a whole percentage from 0 to 100.
function CapField() {
  const [cap, setCap] = useState("20")
  return createElement(CommittedInput, {
    ariaLabel: "Cap",
    disabled: false,
    onCommit: (next: string): CommitOutcome => {
      const percent = Number(next)
      if (!Number.isInteger(percent) || percent > 100) return "A cap is at most 100."
      setCap(next)
      return undefined
    },
    value: cap,
  })
}

it("puts back the value the request holds when an edit is refused", () => {
  Reflect.set(globalThis, "IS_REACT_ACT_ENVIRONMENT", true)
  const container = document.createElement("div")
  document.body.append(container)
  const root = createRoot(container)
  act(() => {
    root.render(createElement(CapField))
  })
  const field = (): HTMLInputElement => {
    const input = container.querySelector("input")
    if (!input) throw new Error("No field")
    return input
  }
  const leave = (text: string) => {
    act(() => {
      field().focus()
      field().value = text
      field().blur()
    })
  }

  leave("150")
  expect(field().value).toBe("20")
  expect(container.querySelector('[role="alert"]')?.textContent).toBe("A cap is at most 100.")

  leave("30")
  expect(field().value).toBe("30")
  expect(container.querySelector('[role="alert"]')).toBeNull()

  act(() => {
    root.unmount()
  })
  container.remove()
})
