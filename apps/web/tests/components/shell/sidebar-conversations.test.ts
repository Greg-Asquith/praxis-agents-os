// apps/web/tests/components/shell/sidebar-conversations.test.ts
// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { createRoot } from "react-dom/client"
import { act, createElement, type ReactNode } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { expect, it, vi } from "vitest"

import { SidebarConversations } from "@/components/shell/sidebar-conversations"
import { conversationsQueryKeys } from "@/features/conversations/api/list-conversations"
import { apiRequest, apiRequestNoContent } from "@/lib/api/client"
import {
  ConversationListActions,
  ConversationActionTrigger,
} from "@/features/conversations/components/conversation/conversation-actions"
import { pinnedConversationsQueryOptions } from "@/features/conversations/api/list-pinned-conversations"
import type {
  Conversation,
  ConversationDetail,
  SharedConversation,
} from "@/features/conversations/types"

vi.mock("@/lib/api/client", () => ({
  setApiRequestHeadersProvider: vi.fn(),
  apiRequest: vi.fn(),
  apiRequestNoContent: vi.fn(),
}))

vi.mock("@tanstack/react-router", () => ({
  useRouter: () => ({}),
  Link: ({
    children,
    to,
    params,
    ...props
  }: {
    children: ReactNode
    to: string
    params?: Record<string, string>
  }) =>
    createElement(
      "a",
      { ...props, href: to.replace(/\$(\w+)/g, (_, key: string) => params?.[key] ?? "") },
      children
    ),
}))

const viewer: SharedConversation = {
  id: "shared",
  workspace_id: "team",
  title: "Team research",
  source: "direct",
  agent_name: "Research assistant",
  created_at: "2026-09-24T09:00:00Z",
  updated_at: "2026-09-24T09:00:00Z",
  last_message_at: null,
  active_run_status: null,
  access: "viewer",
  visibility: "workspace",
  owner_name: "Alex",
  capabilities: { can_reply: false, can_manage_sharing: false, can_stop_sharing: false },
}
const owner: Conversation = {
  ...viewer,
  id: "owned",
  access: "owner",
  user_id: "me",
  created_by: "me",
  description: null,
  status: "active",
  metadata: null,
  unread: false,
  active_agent_id: "agent",
  agent_slug: "research",
  active_run_id: null,
  needs_approval: false,
}

function clientWithPins(pins: ConversationDetail[] = []) {
  const client = new QueryClient()
  client.setQueryData(pinnedConversationsQueryOptions().queryKey, pins)
  return client
}

function sidebar(client = clientWithPins()) {
  return createElement(
    QueryClientProvider,
    { client },
    createElement(SidebarConversations, {
      conversations: [owner, viewer],
      pathname: "/shared-chats/team/shared",
    })
  )
}

it("links viewer rows to the shared chat route and owner rows to the owner route", () => {
  const html = renderToStaticMarkup(sidebar(clientWithPins([viewer])))

  expect(html.match(/href="\/shared-chats\/team\/shared"/g)).toHaveLength(1)
  expect(html.indexOf("/shared-chats/team/shared")).toBeLessThan(
    html.indexOf("/conversations/owned")
  )
  expect(html).toMatch(/<a aria-current="page"[^>]*href="\/shared-chats\/team\/shared"/)
  expect(html).toContain('href="/conversations/owned"')
  expect(html).not.toContain('href="/conversations/shared"')
})

function mount(element: ReactNode) {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
  const host = document.createElement("div")
  document.body.append(host)
  const root = createRoot(host)
  act(() => {
    root.render(element)
  })
  return {
    host,
    cleanup: () => {
      act(() => {
        root.unmount()
      })
      host.remove()
      vi.unstubAllGlobals()
    },
  }
}

it("uses the permissions of the newly opened sidebar row after closing a context menu", () => {
  const { host, cleanup } = mount(sidebar())
  try {
    const link = host.querySelector('a[href="/conversations/owned"]')
    const event = new MouseEvent("contextmenu", {
      bubbles: true,
      cancelable: true,
      clientX: 30,
      clientY: 45,
    })
    act(() => {
      link?.dispatchEvent(event)
    })
    expect(event.defaultPrevented).toBe(true)
    expect(document.querySelectorAll('[role="menuitem"]')).toHaveLength(3)
    act(() => {
      document
        .querySelector('[role="menu"]')
        ?.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }))
    })
    act(() => {
      host
        .querySelector<HTMLButtonElement>('[data-conversation-id="shared"] [aria-haspopup="menu"]')
        ?.click()
    })
    expect(document.querySelectorAll('[role="menuitem"]')).toHaveLength(1)
    expect(
      host.querySelector('[data-conversation-id="shared"] [aria-expanded="true"]')
    ).not.toBeNull()
  } finally {
    cleanup()
  }
})

it("refreshes only pins and lets the user dismiss a failed pin", async () => {
  vi.useFakeTimers()
  const client = clientWithPins()
  const recent = conversationsQueryKeys.list({ limit: 50 })
  const pins = pinnedConversationsQueryOptions().queryKey
  client.setQueryData(recent, { conversations: [owner] })
  vi.mocked(apiRequestNoContent).mockRejectedValueOnce(new Error("Connection lost"))
  vi.mocked(apiRequest).mockResolvedValue({ conversations: [viewer], total: 1 })
  const { host, cleanup } = mount(sidebar(client))
  try {
    await act(async () => {
      host
        .querySelector<HTMLButtonElement>('[data-conversation-id="owned"] [aria-pressed]')
        ?.click()
      await vi.advanceTimersByTimeAsync(1)
    })
    expect(client.getQueryData(pins)).toEqual([viewer])
    expect(client.getQueryState(recent)?.isInvalidated).toBe(false)
    const close = document.querySelector<HTMLButtonElement>('[data-slot="dialog-close"]')
    expect(close).not.toBeNull()
    await act(async () => {
      close?.click()
      await vi.advanceTimersByTimeAsync(1)
    })
    expect(document.querySelector('[role="dialog"]')).toBeNull()
  } finally {
    cleanup()
    client.clear()
    vi.useRealTimers()
  }
})

it("opens the list menu for the selected trigger and keeps the delete confirmation after closing the menu", () => {
  const conversations = [viewer, owner]
  const { host, cleanup } = mount(
    createElement(
      QueryClientProvider,
      { client: clientWithPins() },
      createElement(ConversationListActions, {
        conversations,
        children: conversations.map((conversation) =>
          createElement(ConversationActionTrigger, { key: conversation.id, conversation })
        ),
      })
    )
  )
  try {
    act(() => {
      host.querySelector<HTMLButtonElement>('[data-conversation-id="owned"]')?.click()
    })
    const items = document.querySelectorAll<HTMLElement>('[role="menuitem"]')
    expect(items).toHaveLength(3)
    act(() => {
      items[2]?.click()
    })
    expect(document.querySelector('[role="dialog"],[role="alertdialog"]')).not.toBeNull()
  } finally {
    cleanup()
  }
})
