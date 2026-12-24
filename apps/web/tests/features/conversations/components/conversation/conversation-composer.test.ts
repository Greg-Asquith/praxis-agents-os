// apps/web/tests/features/conversations/components/conversation/conversation-composer.test.ts
// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, createElement, type ReactNode } from "react"
import { createRoot, type Root } from "react-dom/client"
import { afterEach, beforeEach, expect, it, vi } from "vitest"

import type { Agent } from "@/features/agents/types"
import { ConversationComposer } from "@/features/conversations/components/conversation/conversation-composer"
import { integrationsQueryKeys } from "@/features/integrations/api/query-keys"
import type { ActiveContextSelectionValue, DefaultContextRead } from "@/features/integrations/types"
import type { ModelCatalogResponse } from "@/features/models/types"

const controls = vi.hoisted(() => ({
  changeContext: vi.fn<(targets: unknown[]) => void>(),
  selectAgent: vi.fn<(agentId: string) => void>(),
  sendFirstMessage: vi.fn(),
}))

vi.mock("@/features/conversations/conversation-workspace-context", () => ({
  useConversationWorkspace: () => ({
    addPendingUserMessage: vi.fn(),
    removePendingUserMessage: vi.fn(),
    stream: { sendFirstMessage: controls.sendFirstMessage, status: "idle" },
  }),
}))
vi.mock("@/features/workspaces/components/use-active-workspace", () => ({
  useActiveWorkspace: () => ({ workspace: { id: "workspace-1" } }),
}))
vi.mock("@/features/conversations/components/conversation/conversation-context-picker", () => ({
  ConversationContextPicker: () => null,
  NewConversationContextPicker: ({ onChange }: { onChange: (targets: unknown[]) => void }) => {
    controls.changeContext.mockImplementation(onChange)
    return null
  },
}))
vi.mock("@/components/ui/select", () => {
  const Nothing = () => null
  return {
    Select: ({ onValueChange }: { onValueChange: (value: string) => void }) => {
      controls.selectAgent.mockImplementation(onValueChange)
      return null
    },
    SelectContent: Nothing,
    SelectGroup: Nothing,
    SelectItem: Nothing,
    SelectTrigger: Nothing,
    SelectValue: Nothing,
  }
})

const agents = ["agent-1", "agent-2"].map(
  (id) => ({ id, is_active: true, metadata: null, model: null, name: id }) as Agent
)
const modelCatalog: ModelCatalogResponse = {
  decision_models: [],
  defaults: { agent_model: null },
  models: [],
  providers: [],
  video_tools_available: false,
}

function account(id: string): ActiveContextSelectionValue {
  return { integration_resource_id: id, type: "resource" }
}

function agentDefault(target: ActiveContextSelectionValue): DefaultContextRead {
  return {
    member_targets: null,
    missing_provider_keys: [],
    resolved: { entries: [], targets: [target], unavailable: [] },
    source: "agent",
    stale_targets: [],
    targets: [],
  }
}

let root: Root

beforeEach(async () => {
  await mount()
})

async function mount(initialPrompt?: string) {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
  controls.sendFirstMessage.mockReset().mockResolvedValue(undefined)
  const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } })
  for (const agent of agents) {
    queryClient.setQueryData(
      integrationsQueryKeys.defaultContext(agent.id),
      agentDefault(account(`${agent.id}-mailbox`))
    )
  }
  const host = document.createElement("div")
  document.body.append(host)
  root = createRoot(host)
  const composer: ReactNode = createElement(ConversationComposer, {
    agents,
    mode: "create",
    modelCatalog,
    ...(initialPrompt ? { initialPrompt } : {}),
  })
  await act(async () => {
    root.render(createElement(QueryClientProvider, { client: queryClient }, composer))
    await Promise.resolve()
  })
}

afterEach(() => {
  act(() => {
    root.unmount()
  })
  document.body.innerHTML = ""
  vi.unstubAllGlobals()
})

async function send() {
  const prompt = document.querySelector("textarea")
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set?.call(
      prompt,
      "Find the booking"
    )
    prompt?.dispatchEvent(new Event("input", { bubbles: true }))
    await Promise.resolve()
  })
  await act(async () => {
    document.querySelector("form")?.requestSubmit()
    await Promise.resolve()
  })
  return controls.sendFirstMessage.mock.lastCall?.[0] as unknown
}

it("starts with the chosen agent's default until the person changes the picker", async () => {
  act(() => {
    controls.selectAgent("agent-2")
  })
  expect(await send()).toMatchObject({
    active_context: { targets: [account("agent-2-mailbox")] },
    agent_id: "agent-2",
  })

  act(() => {
    controls.changeContext([account("picked")])
  })
  act(() => {
    controls.selectAgent("agent-1")
  })
  expect(await send()).toMatchObject({
    active_context: { targets: [account("picked")] },
    agent_id: "agent-1",
  })
})

it("types a link's prompt in and leaves sending to the person", async () => {
  act(() => {
    root.unmount()
  })
  document.body.innerHTML = ""
  await mount("Build a widget that shows ")
  const textarea = document.querySelector("textarea")
  expect(textarea?.value).toBe("Build a widget that shows ")
  expect(document.activeElement).toBe(textarea)
  expect(controls.sendFirstMessage).not.toHaveBeenCalled()
})
