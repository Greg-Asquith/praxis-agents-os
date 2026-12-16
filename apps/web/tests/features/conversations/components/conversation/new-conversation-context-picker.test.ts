// apps/web/tests/features/conversations/components/conversation/new-conversation-context-picker.test.ts
// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, createElement, type ReactNode } from "react"
import { createRoot, type Root } from "react-dom/client"
import { afterEach, beforeEach, expect, it, vi } from "vitest"

import type { Agent } from "@/features/agents/types"
import { NewConversationContextPicker } from "@/features/conversations/components/conversation/conversation-context-picker"
import { integrationsQueryKeys } from "@/features/integrations/api/query-keys"
import type { DefaultContextRead, IntegrationResource } from "@/features/integrations/types"

const mocks = vi.hoisted(() => ({ apiRequest: vi.fn(), role: "member" }))

vi.mock("@/lib/api/client", () => ({
  apiRequest: mocks.apiRequest,
  setApiRequestHeadersProvider: vi.fn(),
}))
vi.mock("@tanstack/react-router", () => ({ Link: () => null }))
vi.mock("@/features/workspaces/components/use-active-workspace", () => ({
  useActiveWorkspace: () => ({
    workspace: { current_user_role: mocks.role, id: "workspace-1", is_personal: false },
  }),
}))
vi.mock("@/features/integrations/components/context-select", () => ({
  ContextSelect: ({ footer }: { footer: ReactNode }) => footer,
}))

const ownMailbox = {
  connection_owner_scope: "user",
  id: "mailbox-1",
  provider_key: "gmail",
} as IntegrationResource
const picked = { integration_resource_id: ownMailbox.id, type: "resource" as const }
const gmail = { provider_key: "gmail", type: "personal_provider" as const }
const agent = { id: "agent-1", is_builtin: false } as Agent

function defaultContext(overrides: Partial<DefaultContextRead> = {}): DefaultContextRead {
  return {
    member_targets: null,
    missing_provider_keys: [],
    resolved: { entries: [], targets: [], unavailable: [] },
    source: "workspace",
    stale_targets: [],
    targets: [],
    ...overrides,
  }
}

let root: Root

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
  mocks.apiRequest.mockReset().mockResolvedValue({})
  mocks.role = "member"
  const host = document.createElement("div")
  document.body.append(host)
  root = createRoot(host)
})

afterEach(() => {
  act(() => {
    root.unmount()
  })
  document.body.innerHTML = ""
  vi.unstubAllGlobals()
})

function renderPicker(props: { agent?: Agent; defaultContext?: DefaultContextRead } = {}) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } })
  queryClient.setQueryData(integrationsQueryKeys.contextGroups(), { items: [] })
  queryClient.setQueryData(integrationsQueryKeys.enabledResources(), [ownMailbox])
  queryClient.setQueryData(integrationsQueryKeys.providers(), [])
  const picker = createElement(NewConversationContextPicker, {
    agent,
    defaultContext: defaultContext(),
    onChange: vi.fn(),
    value: [picked],
    ...props,
  })
  act(() => {
    root.render(createElement(QueryClientProvider, { client: queryClient }, picker))
  })
}

function agentAction() {
  return [...document.querySelectorAll("button")].find(
    (button) => button.textContent === "Set as Agent Default"
  )
}

it("saves a person's own account on the agent as its service, not as that account", async () => {
  renderPicker()
  await act(async () => {
    agentAction()?.click()
    await Promise.resolve()
  })

  expect(mocks.apiRequest).toHaveBeenCalledWith("/agents/agent-1", {
    body: { default_active_context: { targets: [gmail] } },
    method: "PATCH",
  })
})

it("offers the built-in agent's default only to people who can manage it", () => {
  const builtin = { ...agent, is_builtin: true }
  renderPicker({ agent: builtin })
  expect(agentAction()).toBeUndefined()

  mocks.role = "admin"
  renderPicker({ agent: builtin })
  expect(agentAction()).toBeDefined()
})

it("doesn't offer to save a default the person hasn't changed", () => {
  // Outlook isn't connected for this person, so saving would drop it for everyone.
  renderPicker({
    defaultContext: defaultContext({
      missing_provider_keys: ["outlook"],
      resolved: { entries: [], targets: [picked], unavailable: [] },
      source: "agent",
      targets: [gmail, { provider_key: "outlook", type: "personal_provider" }],
    }),
  })
  expect(agentAction()).toBeUndefined()
})
