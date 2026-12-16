// apps/web/tests/features/conversations/stream/query-cache.test.ts

import { QueryClient } from "@tanstack/react-query"
import { expect, it } from "vitest"

import { conversationsQueryKeys } from "@/features/conversations/api/list-conversations"
import {
  collectStreamSavedFiles,
  invalidateStreamQueries,
  seedStreamQueryCache,
  type StreamSavedFiles,
} from "@/features/conversations/stream/query-cache"
import type { ConversationActiveRunResponse } from "@/features/conversations/types"
import { filesQueryKeys } from "@/features/files/api/list-files"
import { integrationsQueryKeys } from "@/features/integrations/api/query-keys"
import { approvalIdentity } from "../../../support/approvals"

const envelope = { run_id: "run-1", conversation_id: "conversation-1", seq: 1 }

it("preserves the same-run proposal revision through awaiting status and clears it on execution", () => {
  const client = new QueryClient()
  const key = conversationsQueryKeys.activeRun("conversation-1")
  client.setQueryData(key, { active_run: { id: "run-1", status: "running" }, latest_run: null })
  seedStreamQueryCache(client, {
    event: "tool.approval_required",
    data: {
      ...envelope,
      ...approvalIdentity("call"),
      tool_call_id: "call",
      name: "write_file",
      args: {},
      approval_revision: "new-round",
    },
  })
  seedStreamQueryCache(client, {
    event: "run.status",
    data: { ...envelope, status: "awaiting_approval" },
  })
  expect(client.getQueryData<ConversationActiveRunResponse>(key)?.approval_revision).toBe(
    "new-round"
  )
  seedStreamQueryCache(client, { event: "run.status", data: { ...envelope, status: "running" } })
  expect(client.getQueryData<ConversationActiveRunResponse>(key)?.approval_revision).toBeNull()
})

it("refreshes the lists as soon as a run starts in an archived chat", () => {
  const client = new QueryClient()
  const list = conversationsQueryKeys.list()
  const detail = conversationsQueryKeys.detail("conversation-1")
  const start = () => {
    client.setQueryData(list, { conversations: [] })
    seedStreamQueryCache(client, { event: "run.status", data: { ...envelope, status: "running" } })
    return client.getQueryState(list)?.isInvalidated
  }
  client.setQueryData(detail, { status: "active" })
  expect(start()).toBe(false)
  client.setQueryData(detail, { status: "archived" })
  expect(start()).toBe(true)
})

it("refreshes the picker when the agent selects an account, and not when it's refused", () => {
  const client = new QueryClient()
  const key = integrationsQueryKeys.activeContext("conversation-1")
  const select = (result: unknown) => {
    client.setQueryData(key, { targets: [] })
    seedStreamQueryCache(client, {
      event: "tool.result",
      data: { ...envelope, tool_call_id: "select-1", name: "set_active_context", result },
    })
    return client.getQueryState(key)?.isInvalidated
  }
  expect(select("Gmail already has an account selected.")).toBe(false)
  expect(select({ accounts: [], groups: [], unavailable: [] })).toBe(true)
})

it("refreshes Files saved by a nested document edit or a video edit once the stream ends", async () => {
  const client = new QueryClient()
  const saved: StreamSavedFiles = { callNames: new Map(), fileIds: new Set() }
  const nested = { ...envelope, tool_call_id: "child-1", parent_tool_call_id: "script-1" }
  collectStreamSavedFiles(saved, {
    event: "tool.call",
    data: { ...nested, name: "edit_workbook", args: null },
  })
  // Nested results can arrive without a name.
  collectStreamSavedFiles(saved, {
    event: "tool.result",
    data: {
      ...nested,
      name: null,
      result: {
        file_id: "file-1",
        name: "Budget.xlsx",
        revision_id: "revision-2",
        revision_number: 2,
        changes: [],
      },
    },
  })
  collectStreamSavedFiles(saved, {
    event: "tool.result",
    data: {
      ...envelope,
      tool_call_id: "edit-1",
      name: "edit_video",
      result: {
        file_id: "file-3",
        name: "cup.mp4",
        media_type: "video/mp4",
        model: "omni-1.2-flash",
        revision_number: 2,
      },
    },
  })
  for (const key of [
    filesQueryKeys.list({}),
    filesQueryKeys.revisions("file-1"),
    filesQueryKeys.detail("file-2"),
    filesQueryKeys.preview("file-3"),
  ]) {
    client.setQueryData(key, { stale: true })
  }

  await invalidateStreamQueries(client, {
    conversationCreated: false,
    conversationId: "conversation-1",
    savedFileIds: saved.fileIds,
    status: "completed",
  })

  const invalidated = (key: readonly unknown[]) => client.getQueryState(key)?.isInvalidated
  expect(invalidated(filesQueryKeys.list({}))).toBe(true)
  expect(invalidated(filesQueryKeys.revisions("file-1"))).toBe(true)
  expect(invalidated(filesQueryKeys.detail("file-2"))).toBe(false)
  // The edited video's cached preview is the previous version's clip.
  expect(invalidated(filesQueryKeys.preview("file-3"))).toBe(true)
})

it("refreshes the Files list for generated and cut clips, which are new Files", async () => {
  const client = new QueryClient()
  const saved: StreamSavedFiles = { callNames: new Map(), fileIds: new Set() }
  const clip = { media_type: "video/mp4", name: "cup.mp4" }
  collectStreamSavedFiles(saved, {
    event: "tool.result",
    data: {
      ...envelope,
      tool_call_id: "generate-1",
      name: "generate_video",
      result: {
        ...clip,
        file_id: "file-4",
        model: "omni-1.2-flash",
        aspect_ratio: "9:16",
        resolution: "720p",
        duration_seconds: 8,
      },
    },
  })
  collectStreamSavedFiles(saved, {
    event: "tool.result",
    data: {
      ...envelope,
      tool_call_id: "cut-1",
      name: "cut_video_clips",
      result: {
        saved: 1,
        clips: [
          { ...clip, file_id: "file-5", index: 0, status: "saved", segments: [] },
          { index: 1, name: "failed.mp4", status: "failed", segments: [] },
        ],
      },
    },
  })
  client.setQueryData(filesQueryKeys.list({}), { stale: true })

  await invalidateStreamQueries(client, {
    conversationCreated: false,
    conversationId: "conversation-1",
    savedFileIds: saved.fileIds,
    status: "completed",
  })

  expect([...saved.fileIds]).toEqual(["file-4", "file-5"])
  expect(client.getQueryState(filesQueryKeys.list({}))?.isInvalidated).toBe(true)
})
