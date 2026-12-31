// apps/web/src/features/conversations/stream/query-cache.ts

import type { QueryClient } from "@tanstack/react-query"

import { conversationsQueryKeys } from "@/features/conversations/api/list-conversations"
import type {
  AgentRun,
  AgentRunStatus,
  Conversation,
  ConversationActiveRunResponse,
  ConversationMessagesResponse,
} from "@/features/conversations/types"
import type { StreamEvent, StreamRunStatus } from "@/features/conversations/stream/protocol"
import { artifactQueryKeys } from "@/features/artifacts/api/list-artifacts"
import {
  CREATE_ARTIFACT_TOOL_NAME,
  UPDATE_ARTIFACT_TOOL_NAME,
  artifactToolResult,
} from "@/features/conversations/native-tools/artifact-tools"
import {
  SET_ACTIVE_CONTEXT_TOOL_NAME,
  selectedContextResult,
} from "@/features/conversations/native-tools/context-selection"
import { documentToolResult } from "@/features/conversations/native-tools/document-tools"
import {
  CUT_VIDEO_CLIPS_TOOL_NAME,
  EDIT_VIDEO_TOOL_NAME,
  GENERATE_VIDEO_TOOL_NAME,
  cutVideoClipsResult,
  editVideoResult,
  generateVideoResult,
} from "@/features/conversations/native-tools/video-tools"
import { filesQueryKeys } from "@/features/files/api/list-files"
import { integrationsQueryKeys } from "@/features/integrations/api/query-keys"

export const EMPTY_CONVERSATION_MESSAGES = {
  messages: [],
  runs: {},
  total: 0,
} satisfies ConversationMessagesResponse

export function seedStreamQueryCache(queryClient: QueryClient, streamEvent: StreamEvent) {
  if (streamEvent.event === "conversation.created") {
    const conversation = streamEvent.data.conversation
    queryClient.setQueryData(conversationsQueryKeys.detail(conversation.id), conversation)
    queryClient.setQueryData<ConversationMessagesResponse>(
      conversationsQueryKeys.messages(conversation.id),
      (current) => current ?? EMPTY_CONVERSATION_MESSAGES
    )
    queryClient.setQueryData<ConversationActiveRunResponse>(
      conversationsQueryKeys.activeRun(conversation.id),
      (current) =>
        current ?? {
          active_run: buildStreamAgentRun(
            conversation,
            streamEvent.data.run_id,
            conversation.active_run_status ?? "pending"
          ),
          latest_run: null,
          approval_expires_at: null,
        }
    )
    return
  }

  if (streamEvent.event === "conversation.updated") {
    queryClient.setQueryData(
      conversationsQueryKeys.detail(streamEvent.data.conversation.id),
      streamEvent.data.conversation
    )
    return
  }

  if (streamEvent.event === "tool.approval_required") {
    const approvalRevision = streamEvent.data.approval_revision
    queryClient.setQueryData<ConversationActiveRunResponse>(
      conversationsQueryKeys.activeRun(streamEvent.data.conversation_id),
      (current) =>
        current?.active_run?.id === streamEvent.data.run_id
          ? { ...current, approval_revision: approvalRevision }
          : current
    )
  }

  // The agent selected an account, so the picker shows it while the run is still going.
  if (
    streamEvent.event === "tool.result" &&
    streamEvent.data.name === SET_ACTIVE_CONTEXT_TOOL_NAME &&
    selectedContextResult(streamEvent.data.result)
  ) {
    void queryClient.invalidateQueries({
      queryKey: integrationsQueryKeys.activeContext(streamEvent.data.conversation_id),
    })
    return
  }

  // A new version of an Artifact on show has settings the cached Artifact doesn't list.
  if (
    streamEvent.event === "tool.result" &&
    (streamEvent.data.name === CREATE_ARTIFACT_TOOL_NAME ||
      streamEvent.data.name === UPDATE_ARTIFACT_TOOL_NAME)
  ) {
    const saved = artifactToolResult(streamEvent.data.result)
    if (saved) {
      void queryClient.invalidateQueries({
        queryKey: artifactQueryKeys.detail(saved.artifact_id),
      })
    }
    return
  }

  if (streamEvent.event !== "run.status") {
    return
  }

  const conversationId = streamEvent.data.conversation_id
  const status = streamEvent.data.status
  if (status === "queued") {
    return
  }
  const detailKey = conversationsQueryKeys.detail(conversationId)
  if (queryClient.getQueryData<Conversation>(detailKey)?.status === "archived") {
    // A reply restores the chat, so show it in the lists while the run is still going.
    void queryClient.invalidateQueries({ queryKey: conversationsQueryKeys.lists() })
    void queryClient.invalidateQueries({ queryKey: detailKey })
  }
  queryClient.setQueryData<Conversation>(detailKey, (current) =>
    current
      ? {
          ...current,
          active_run_id: isActiveRunStatus(status) ? streamEvent.data.run_id : null,
          active_run_status: isActiveRunStatus(status) ? status : null,
          needs_approval: status === "awaiting_approval",
        }
      : current
  )
  queryClient.setQueryData<ConversationActiveRunResponse>(
    conversationsQueryKeys.activeRun(conversationId),
    (current) => {
      if (!isActiveRunStatus(status)) {
        return {
          active_run: null,
          latest_run: current?.active_run
            ? { ...current.active_run, status }
            : (current?.latest_run ?? null),
          approval_expires_at: null,
        }
      }

      if (current?.active_run?.id === streamEvent.data.run_id) {
        return {
          active_run: {
            ...current.active_run,
            status,
          },
          latest_run: current.latest_run,
          ...(current.approval_revision
            ? {
                approval_revision:
                  status === "awaiting_approval" ? current.approval_revision : null,
              }
            : {}),
          approval_expires_at:
            status === "awaiting_approval" ? (current.approval_expires_at ?? null) : null,
        }
      }

      const conversation = queryClient.getQueryData<Conversation>(
        conversationsQueryKeys.detail(conversationId)
      )
      return {
        active_run: conversation
          ? buildStreamAgentRun(conversation, streamEvent.data.run_id, status)
          : null,
        latest_run: current?.latest_run ?? null,
        approval_expires_at: null,
      }
    }
  )
}

// Nested Code Mode results can arrive without a name, so names come from their tool.call events.
export type StreamSavedFiles = { callNames: Map<string, string>; fileIds: Set<string> }

export function collectStreamSavedFiles(saved: StreamSavedFiles, streamEvent: StreamEvent) {
  if (streamEvent.event === "tool.call") {
    saved.callNames.set(streamEvent.data.tool_call_id, streamEvent.data.name)
    return
  }
  if (streamEvent.event !== "tool.result") return
  const name = streamEvent.data.name ?? saved.callNames.get(streamEvent.data.tool_call_id)
  const result = name ? documentToolResult(name, streamEvent.data.result) : null
  if (result?.kind === "edit" || result?.kind === "create") saved.fileIds.add(result.file.fileId)
  for (const fileId of savedVideoFileIds(name, streamEvent.data.result)) saved.fileIds.add(fileId)
}

// An edited video is a new revision of the same File, so its cached preview is the old clip;
// generated and cut clips are new Files the Files list hasn't seen.
function savedVideoFileIds(name: string | undefined, result: unknown): string[] {
  if (name === EDIT_VIDEO_TOOL_NAME) {
    const edited = editVideoResult(result)
    return edited ? [edited.video.fileId] : []
  }
  if (name === GENERATE_VIDEO_TOOL_NAME) {
    const generated = generateVideoResult(result)
    return generated ? [generated.video.fileId] : []
  }
  if (name === CUT_VIDEO_CLIPS_TOOL_NAME) {
    const cut = cutVideoClipsResult(result)
    return (cut?.clips ?? []).flatMap((clip) =>
      clip.shapes.flatMap((shape) => (shape.video ? [shape.video.fileId] : []))
    )
  }
  return []
}

export async function invalidateStreamQueries(
  queryClient: QueryClient,
  {
    conversationCreated,
    conversationId,
    savedFileIds,
    status,
  }: {
    conversationCreated: boolean
    conversationId: string | null
    savedFileIds: ReadonlySet<string>
    status: AgentRunStatus | null
  }
) {
  const invalidations = [
    queryClient.invalidateQueries({ queryKey: conversationsQueryKeys.lists() }),
  ]

  // Document and video tools save new Files and revisions, so refresh Files once the stream ends.
  if (savedFileIds.size > 0) {
    invalidations.push(queryClient.invalidateQueries({ queryKey: filesQueryKeys.lists() }))
    for (const fileId of savedFileIds) {
      // The detail key prefixes revisions, preview, and revision-content keys.
      invalidations.push(queryClient.invalidateQueries({ queryKey: filesQueryKeys.detail(fileId) }))
    }
  }

  if (conversationId !== null && shouldInvalidateConversationDetails(status, conversationCreated)) {
    invalidations.push(
      queryClient.invalidateQueries({
        queryKey: conversationsQueryKeys.detail(conversationId),
      }),
      queryClient.invalidateQueries({
        queryKey: conversationsQueryKeys.messages(conversationId),
      }),
      queryClient.invalidateQueries({
        queryKey: conversationsQueryKeys.activeRun(conversationId),
      })
    )
  }

  await Promise.all(invalidations)
}

function shouldInvalidateConversationDetails(
  status: AgentRunStatus | null,
  conversationCreated: boolean
) {
  return !(status === "failed" && conversationCreated)
}

export function streamActiveRunFromState({
  conversation,
  done,
  runId,
  status,
}: {
  conversation: Conversation
  done: boolean
  runId: string | null
  status: StreamRunStatus | "idle"
}): AgentRun | null | undefined {
  const persistedStatus = status === "queued" ? "pending" : status
  if (runId === null || done || !isActiveRunStatus(persistedStatus)) {
    return undefined
  }

  return buildStreamAgentRun(conversation, runId, persistedStatus)
}

function buildStreamAgentRun(
  conversation: Conversation,
  runId: string,
  status: AgentRunStatus
): AgentRun | null {
  if (!isActiveRunStatus(status) || conversation.active_agent_id === null) {
    return null
  }

  return {
    id: runId,
    conversation_id: conversation.id,
    agent_id: conversation.active_agent_id,
    workspace_id: conversation.workspace_id,
    user_id: conversation.user_id,
    parent_run_id: null,
    delegation_depth: 0,
    trigger:
      conversation.source === "scheduled"
        ? "scheduled"
        : conversation.source === "delegated"
          ? "delegated"
          : conversation.source === "event"
            ? "event"
            : "interactive",
    status,
    model_name: null,
    started_at: null,
    completed_at: null,
    failed_at: null,
    lease_expires_at: null,
    error_code: null,
    outcome: null,
    completion_json: null,
    error_message: null,
    created_at: conversation.created_at,
    updated_at: conversation.updated_at,
  }
}

function isActiveRunStatus(status: AgentRunStatus | "idle"): status is AgentRunStatus {
  return status === "pending" || status === "running" || status === "awaiting_approval"
}
