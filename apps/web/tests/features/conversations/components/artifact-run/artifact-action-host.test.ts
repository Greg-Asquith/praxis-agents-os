// apps/web/tests/features/conversations/components/artifact-run/artifact-action-host.test.ts
// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, createElement, use } from "react"
import { createRoot, type Root } from "react-dom/client"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import {
  ArtifactActionContext,
  type ArtifactActionRequest,
} from "@/features/artifacts/artifact-action-context"
import { ArtifactActionHost } from "@/features/conversations/components/artifact-run/artifact-action-host"
import {
  STREAM_PROTOCOL_VERSION,
  STREAM_VERSION_HEADER,
} from "@/features/conversations/stream/protocol"
import { apiFetch, apiRequest } from "@/lib/api/client"
import { ApiError } from "@/lib/api/errors"

vi.mock(import("@/lib/api/client"), async (importOriginal) => ({
  ...(await importOriginal()),
  apiFetch: vi.fn(),
  apiRequest: vi.fn(),
}))

const request = vi.mocked(apiRequest)
const resume = vi.mocked(apiFetch)

const CHANGE: ArtifactActionRequest = {
  artifactId: "artifact-1",
  versionId: "version-1",
  action: {
    key: "pause",
    label: "Pause Campaign",
    tool_label: "Pause Campaigns",
    provider_key: null,
    provider_label: null,
    account_id: null,
    account_label: null,
    details: [],
    inputs: [],
  },
  values: {},
  isOpen: () => true,
}
const APPROVAL_STATE = {
  approval_revision: "revision-1",
  run_id: "run-1",
  conversation_id: "conversation-1",
  delegations: [],
  approvals: [
    {
      root_run_id: "run-1",
      approval_id: "approval-1",
      owner_run_id: "run-1",
      tool_call_id: "call-1",
      name: "pause_campaigns",
      args: { campaign: "Spring" },
    },
  ],
}

let root: Root
let runAction: (change: ArtifactActionRequest) => Promise<string>

function Frame() {
  const run = use(ArtifactActionContext)
  if (run) runAction = run
  return null
}

beforeEach(async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
  request.mockReset()
  resume.mockReset()
  request.mockImplementation((path: string) => {
    if (path.endsWith("/approval-state")) return Promise.resolve(APPROVAL_STATE)
    if (path.endsWith("/actions")) {
      return Promise.resolve({ status: "awaiting_approval", run_id: "run-1", reason: null })
    }
    if (path.endsWith("/actions/run-1")) {
      return Promise.resolve({ status: "running", run_id: "run-1", reason: null })
    }
    return Promise.resolve({ tools: [], run: { conversation_id: "conversation-1" } })
  })
  const host = document.createElement("div")
  document.body.append(host)
  root = createRoot(host)
  await act(async () => {
    root.render(
      createElement(QueryClientProvider, {
        client: new QueryClient(),
        children: createElement(ArtifactActionHost, { children: createElement(Frame) }),
      })
    )
    await Promise.resolve()
  })
})

afterEach(() => {
  act(() => {
    root.unmount()
  })
  document.body.innerHTML = ""
  vi.unstubAllGlobals()
})

const callsTo = (ending: string) => request.mock.calls.filter(([path]) => path.endsWith(ending))

function button(name: string) {
  return [...document.querySelectorAll("button")].find(
    (item) => item.textContent.trim() === name || item.getAttribute("aria-label") === name
  )
}

async function click(name: string) {
  // The first dialog waits for its code to load.
  await vi.waitFor(
    () => {
      expect(button(name)).toBeDefined()
    },
    { timeout: 10_000 }
  )
  await act(async () => {
    button(name)?.click()
    await Promise.resolve()
  })
}

async function start() {
  let answer = Promise.resolve("")
  await act(async () => {
    answer = runAction(CHANGE)
    await Promise.resolve()
  })
  return answer
}

describe("ArtifactActionHost", () => {
  it("starts no second run, and cancels a change closed before a decision", async () => {
    let first = Promise.resolve("")
    let second = Promise.resolve("")
    await act(async () => {
      first = runAction(CHANGE)
      second = runAction(CHANGE)
      await Promise.resolve()
    })
    await expect(second).resolves.toBe("unavailable")
    expect(callsTo("/actions")).toHaveLength(1)

    await click("Close")
    await expect(first).resolves.toBe("cancelled")
    expect(callsTo("/agent-runs/run-1/cancel")).toHaveLength(1)
  })

  it("never cancels an approved change, or calls it cancelled, when closed early", async () => {
    let finishStream: () => void = () => undefined
    resume.mockReturnValue(
      new Promise<Response>((resolve) => {
        finishStream = () => {
          resolve(
            new Response("", { headers: { [STREAM_VERSION_HEADER]: STREAM_PROTOCOL_VERSION } })
          )
        }
      })
    )
    const answer = start()

    await click("Approve")
    expect(resume).toHaveBeenCalledTimes(1)
    await click("Close")
    await act(async () => {
      finishStream()
      await Promise.resolve()
    })
    await expect(answer).resolves.toBe("unknown")
    expect(callsTo("/agent-runs/run-1/cancel")).toHaveLength(0)

    // Closed and answered, so another change can start.
    await act(async () => {
      void runAction(CHANGE)
      await Promise.resolve()
    })
    expect(callsTo("/actions")).toHaveLength(2)
  })

  it("cancels a change closed while its decision failed to send", async () => {
    let failSend: () => void = () => undefined
    resume.mockReturnValue(
      new Promise<Response>((_resolve, reject) => {
        failSend = () => {
          reject(new TypeError("Failed to fetch"))
        }
      })
    )
    const answer = start()
    await click("Approve")
    request.mockImplementation((path: string) =>
      Promise.resolve(
        path.endsWith("/actions/run-1")
          ? { status: "awaiting_approval", run_id: "run-1", reason: null }
          : APPROVAL_STATE
      )
    )
    await click("Close")
    await act(async () => {
      failSend()
      await Promise.resolve()
    })

    await expect(answer).resolves.toBe("cancelled")
    expect(callsTo("/agent-runs/run-1/cancel")).toHaveLength(1)
  })

  it("asks again with the same request ID when the first answer is lost", async () => {
    const answer = { status: "limited", run_id: null, reason: "daily_limit" }
    request.mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValueOnce(answer)

    await expect(start()).resolves.toBe("limited")

    const ids = callsTo("/actions").map(
      ([, options]) => (options as { body?: { request_id?: string } } | undefined)?.body?.request_id
    )
    expect(ids).toHaveLength(2)
    expect(ids[0]).toBe(ids[1])
  })

  it("says nothing changed when the run ended before the decision arrived", async () => {
    resume.mockRejectedValue(
      new ApiError({ status: 409, message: "Not awaiting approval", problem: null })
    )
    const answer = start()
    await vi.waitFor(() => {
      expect(button("Approve")).toBeDefined()
    })
    request.mockImplementation((path: string) =>
      Promise.resolve(
        path.endsWith("/actions/run-1")
          ? { status: "no_result", run_id: "run-1", reason: null }
          : APPROVAL_STATE
      )
    )

    await click("Approve")

    await expect(answer).resolves.toBe("cancelled")
  })
})
