// apps/web/src/features/conversations/stream/use-agent-stream.ts

import { useCallback, useEffect, useReducer, useRef } from "react"
import { useQueryClient } from "@tanstack/react-query"

import { createConversationStream } from "@/features/conversations/api/create-conversation-stream"
import { createTurnStream } from "@/features/conversations/api/create-turn-stream"
import { resumeRunStream } from "@/features/conversations/api/resume-run-stream"
import type {
  AgentRunStatus,
  AgentRunResumeRequest,
  ConversationCreateRequest,
  ConversationTurnCreateRequest,
} from "@/features/conversations/types"
import {
  agentStreamReducer,
  initialAgentStreamState,
  type AgentStreamAction,
  type AgentStreamState,
} from "@/features/conversations/stream/reducer"
import { parseSseStream } from "@/features/conversations/stream/sse"
import {
  STREAM_PROTOCOL_VERSION,
  STREAM_VERSION_HEADER,
  type StreamError,
} from "@/features/conversations/stream/protocol"
import {
  collectStreamSavedFiles,
  invalidateStreamQueries,
  type StreamSavedFiles,
  seedStreamQueryCache,
} from "@/features/conversations/stream/query-cache"
import { ApiError, parseApiError } from "@/lib/api/errors"

type SendTurnInput = {
  conversationId: string
  payload: ConversationTurnCreateRequest
}

type ResumeRunInput = {
  conversationId: string
  runId: string
  payload: AgentRunResumeRequest
}

type StreamRequest = (signal: AbortSignal) => Promise<Response>

type UseAgentStreamOptions = {
  onConversationCreated?: (conversationId: string) => void
}

const STREAMING_STATUSES = new Set(["pending", "queued", "running"])

export function useAgentStream({ onConversationCreated }: UseAgentStreamOptions = {}) {
  const queryClient = useQueryClient()
  const abortControllerRef = useRef<AbortController | null>(null)
  const [state, reducerDispatch] = useReducer(agentStreamReducer, initialAgentStreamState)
  const stateRef = useRef(initialAgentStreamState)
  const dispatch = useCallback((action: AgentStreamAction) => {
    stateRef.current = agentStreamReducer(stateRef.current, action)
    reducerDispatch(action)
  }, [])

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort()
      abortControllerRef.current = null
    }
  }, [])

  const runStream = useCallback(
    async (targetConversationId: string | null, request: StreamRequest) => {
      if (abortControllerRef.current !== null) {
        if (blocksNewStream(stateRef.current, targetConversationId)) {
          throw new Error("An agent stream is already running.")
        }

        // Detaching only closes this tab's connection; the server run carries on.
        abortControllerRef.current.abort()
        abortControllerRef.current = null
      }

      const abortController = new AbortController()
      abortControllerRef.current = abortController
      dispatch({ type: "start", conversationId: targetConversationId })

      let observedConversationId: string | null = null
      let observedDoneStatus: AgentRunStatus | null = null
      let observedConversationCreated = false
      let streamClosedNormally = false
      const savedFiles: StreamSavedFiles = { callNames: new Map(), fileIds: new Set() }

      try {
        const response = await request(abortController.signal)
        await assertStreamResponse(response)
        dispatch({ type: "connect" })

        for await (const streamEvent of parseSseStream(response.body)) {
          if (abortController.signal.aborted) break
          observedConversationId = streamEvent.data.conversation_id
          if (streamEvent.event === "done") {
            observedDoneStatus = streamEvent.data.status
          }
          dispatch({ type: "event", event: streamEvent })
          seedStreamQueryCache(queryClient, streamEvent)
          collectStreamSavedFiles(savedFiles, streamEvent)
          if (streamEvent.event === "conversation.created") {
            observedConversationCreated = true
            onConversationCreated?.(streamEvent.data.conversation.id)
          }
        }
        streamClosedNormally = true
      } catch (error) {
        if (isAbortError(error)) {
          if (shouldFinalizeAbort(abortControllerRef.current, abortController)) {
            dispatch({ type: "abort" })
          }
          return
        }

        dispatch({ type: "fail", error: toStreamError(error) })
        throw error
      } finally {
        if (abortControllerRef.current === abortController) {
          abortControllerRef.current = null
          dispatch({ type: "disconnect" })
        }
        const closedWithoutDone = streamClosedNormally && observedDoneStatus === null
        if (closedWithoutDone) {
          dispatch({ type: "finishClosedStream" })
        }
        await invalidateStreamQueries(queryClient, {
          conversationCreated: observedConversationCreated,
          conversationId: observedConversationId,
          savedFileIds: savedFiles.fileIds,
          status: observedDoneStatus,
        })
        // Route reconciliation clears settled drafts after their persisted replacement renders.
      }
    },
    [dispatch, onConversationCreated, queryClient]
  )

  const sendFirstMessage = useCallback(
    (payload: ConversationCreateRequest) =>
      runStream(null, (signal) => createConversationStream(payload, { signal })),
    [runStream]
  )

  const sendTurn = useCallback(
    ({ conversationId, payload }: SendTurnInput) =>
      runStream(conversationId, (signal) =>
        createTurnStream({ conversationId, payload }, { signal })
      ),
    [runStream]
  )

  const resumeRun = useCallback(
    ({ conversationId, runId, payload }: ResumeRunInput) =>
      runStream(conversationId, (signal) => resumeRunStream({ runId, payload }, { signal })),
    [runStream]
  )

  const abort = useCallback(() => {
    abortControllerRef.current?.abort()
    abortControllerRef.current = null
  }, [])

  const reset = useCallback(() => {
    dispatch({ type: "reset" })
  }, [dispatch])

  const isStreaming = !state.done && STREAMING_STATUSES.has(state.status)

  return {
    ...state,
    abort,
    isCreatingConversation: isStreaming && state.conversationId === null,
    isStreaming,
    reset,
    resumeRun,
    sendFirstMessage,
    sendTurn,
  }
}

export function blocksNewStream(
  current: Pick<AgentStreamState, "conversationId" | "status">,
  targetConversationId: string | null
) {
  if (current.status === "awaiting_approval") return false
  return current.conversationId === null || current.conversationId === targetConversationId
}

async function assertStreamResponse(response: Response) {
  if (!response.ok) {
    throw await parseApiError(response)
  }

  const version = response.headers.get(STREAM_VERSION_HEADER)
  if (version !== STREAM_PROTOCOL_VERSION) {
    throw new Error(
      `Unsupported agent stream version "${version ?? "missing"}"; expected "${STREAM_PROTOCOL_VERSION}".`
    )
  }
}

function toStreamError(error: unknown): StreamError {
  if (error instanceof ApiError) {
    return { code: `http_${String(error.status)}`, message: error.message }
  }

  if (error instanceof Error) {
    return { code: "stream_failed", message: error.message }
  }

  return { code: "stream_failed", message: "The agent stream failed." }
}

function isAbortError(error: unknown) {
  return error instanceof Error && error.name === "AbortError"
}

function shouldFinalizeAbort(
  currentController: AbortController | null,
  abortedController: AbortController
) {
  return currentController === null || currentController === abortedController
}
