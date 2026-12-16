// apps/web/tests/features/schedules/components/schedule-form.test.ts
// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, createElement, type ReactNode } from "react"
import { createRoot, type Root } from "react-dom/client"
import { afterEach, beforeEach, expect, it, vi } from "vitest"

import { integrationsQueryKeys } from "@/features/integrations/api/query-keys"
import type { ActiveContextSelectionValue, DefaultContextRead } from "@/features/integrations/types"
import { ScheduleForm } from "@/features/schedules/components/schedule-form"
import type { ScheduleFormFieldSetter } from "@/features/schedules/components/schedule-form-model"
import type { ScheduleCreateRequest } from "@/features/schedules/types"

const controls = vi.hoisted(() => ({ setField: vi.fn() }))

vi.mock("@/components/forms/form-wizard", () => ({
  FormWizard: ({ children }: { children: (stepId: string) => ReactNode }) => children("run"),
}))
vi.mock("@/features/schedules/components/schedule-run-section", () => ({
  ScheduleRunSection: ({ setField }: { setField: ScheduleFormFieldSetter }) => {
    controls.setField.mockImplementation(setField)
    return null
  },
}))
vi.mock("@/features/schedules/components/use-schedule-preview", () => ({
  useSchedulePreview: () => null,
}))

function account(id: string): ActiveContextSelectionValue {
  return { integration_resource_id: id, type: "resource" }
}

function resolvedDefault(target: ActiveContextSelectionValue): DefaultContextRead {
  return {
    member_targets: null,
    missing_provider_keys: [],
    resolved: { entries: [], targets: [target], unavailable: [] },
    source: "agent",
    stale_targets: [],
    targets: [],
  }
}

const setField: ScheduleFormFieldSetter = (field, value) => {
  act(() => {
    controls.setField(field, value)
  })
}

const onSubmit = vi.fn<(payload: ScheduleCreateRequest) => Promise<void>>()
let root: Root

beforeEach(async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")))
  onSubmit.mockReset().mockResolvedValue(undefined)
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: Infinity } },
  })
  for (const [agentId, target] of [
    [null, "usual"],
    ["agent-1", "agent-1-mailbox"],
    ["agent-2", "agent-2-mailbox"],
  ] as const) {
    queryClient.setQueryData(
      integrationsQueryKeys.defaultContext(agentId),
      resolvedDefault(account(target))
    )
  }
  const host = document.createElement("div")
  document.body.append(host)
  root = createRoot(host)
  await act(async () => {
    root.render(
      createElement(
        QueryClientProvider,
        { client: queryClient },
        createElement(ScheduleForm, {
          agents: [],
          cancelLabel: "Cancel",
          contextGroups: [],
          isSubmitting: false,
          mode: "create",
          onSubmit,
          resources: [],
        })
      )
    )
    await Promise.resolve()
  })
  setField("name", "Weekly review")
  setField("defaultPrompt", "Review the account.")
})

afterEach(() => {
  act(() => {
    root.unmount()
  })
  document.body.innerHTML = ""
  vi.unstubAllGlobals()
})

async function submittedContext() {
  await act(async () => {
    document
      .querySelector("form")
      ?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }))
    await new Promise((resolve) => setTimeout(resolve, 0))
  })
  return onSubmit.mock.lastCall?.[0].active_context
}

it("follows the chosen agent's default until the person edits the context", async () => {
  setField("agentId", "agent-1")
  setField("agentId", "agent-2")
  expect(await submittedContext()).toEqual({ targets: [account("agent-2-mailbox")] })

  setField("activeContext", null)
  setField("agentId", "agent-1")
  expect(await submittedContext()).toBeNull()
})

it("doesn't save a schedule whose default context failed to load", async () => {
  setField("agentId", "agent-3")
  await submittedContext()
  expect(onSubmit).not.toHaveBeenCalled()
})
