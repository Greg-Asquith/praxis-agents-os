// apps/web/src/features/conversations/components/artifact-run/artifact-action-host.tsx

import {
  Component,
  lazy,
  useCallback,
  Suspense,
  useEffect,
  useEffectEvent,
  useRef,
  useState,
  type ReactNode,
} from "react"

import {
  ArtifactActionContext,
  type ArtifactActionRequest,
} from "@/features/artifacts/artifact-action-context"
import { readArtifactAction } from "@/features/artifacts/api/read-artifact-action"
import { runArtifactAction } from "@/features/artifacts/api/run-artifact-action"
import type { ArtifactActionResult } from "@/features/artifacts/types"
import { useCancelAgentRunMutation } from "@/features/conversations/api/cancel-run"
import { ApiError } from "@/lib/api/errors"
import type { ArtifactActionStatus } from "@/lib/widgets"

const ArtifactActionDialog = lazy(() =>
  import("@/features/conversations/components/artifact-run/artifact-action-dialog").then(
    (module) => ({ default: module.ArtifactActionDialog })
  )
)

// The one change under way in the app, from the request until its dialog has closed.
type ActiveChange = {
  runId: string | null
  // True once a decision has left the app.
  sent: boolean
  // Answers the frame. Only the first call counts.
  settle: (status: ArtifactActionStatus) => void
}

type PendingChange = Pick<ArtifactActionRequest, "action" | "artifactId"> & { runId: string }

// Lets one Artifact frame at a time ask for a change, and shows its approval over the page.
export function ArtifactActionHost({ children }: { children: ReactNode }) {
  const activeRef = useRef<ActiveChange | null>(null)
  const mountedRef = useRef(true)
  const [pending, setPending] = useState<PendingChange | null>(null)
  const { mutate: cancelRun } = useCancelAgentRunMutation()

  // The dialog can't be shown, so a run nobody has decided on is cancelled.
  const abandon = useCallback(
    (status: ArtifactActionStatus) => {
      const active = activeRef.current
      if (!active?.runId) return
      activeRef.current = null
      if (!active.sent) cancelRun({ runId: active.runId })
      active.settle(active.sent ? "unknown" : status)
    },
    [cancelRun]
  )

  const abandonOnUnmount = useEffectEvent(() => {
    abandon("cancelled")
  })
  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      // Waits a moment, because React can run this and then mount again.
      queueMicrotask(() => {
        if (!mountedRef.current) abandonOnUnmount()
      })
    }
  }, [])

  const runAction = useCallback(
    async (request: ArtifactActionRequest): Promise<ArtifactActionStatus> => {
      // Reserved before anything is asked of the server, so a second request starts no run.
      if (activeRef.current) return "unavailable"
      const active: ActiveChange = { runId: null, sent: false, settle: () => undefined }
      activeRef.current = active
      const { action, artifactId, isOpen } = request
      const result = await startChange(request)
      if (typeof result !== "string" && result.status === "awaiting_approval" && result.run_id) {
        const runId = result.run_id
        active.runId = runId
        return new Promise((resolve) => {
          active.settle = resolve
          if (!mountedRef.current || !isOpen()) {
            abandon("cancelled")
            return
          }
          setPending({ action, artifactId, runId })
        })
      }
      activeRef.current = null
      if (typeof result === "string") return result
      if (result.status === "done" && result.run_id) {
        // Only this read clears the saved answers, so the page can show the change.
        await readArtifactAction({ artifactId, runId: result.run_id }).catch(() => undefined)
      }
      return statusAtStart(result.status)
    },
    [abandon]
  )

  // The change a dialog was opened for. A later one is never settled by an earlier dialog.
  function changeOf(runId: string) {
    return activeRef.current?.runId === runId ? activeRef.current : null
  }

  function release() {
    activeRef.current = null
    setPending(null)
  }

  return (
    <ArtifactActionContext value={runAction}>
      {children}
      {pending ? (
        <DialogBoundary
          key={pending.runId}
          onError={() => {
            abandon("failed")
            release()
          }}
        >
          <Suspense fallback={null}>
            <ArtifactActionDialog
              {...pending}
              onDone={release}
              onOutcome={(status) => {
                changeOf(pending.runId)?.settle(status)
              }}
              onSent={() => {
                const change = changeOf(pending.runId)
                if (change) change.sent = true
              }}
            />
          </Suspense>
        </DialogBoundary>
      ) : null}
    </ArtifactActionContext>
  )
}

// Returns the server's answer, or the word for a request it never answered.
async function startChange({
  action,
  artifactId,
  values,
  versionId,
}: ArtifactActionRequest): Promise<ArtifactActionResult | ArtifactActionStatus> {
  const input = {
    artifactId,
    versionId,
    key: action.key,
    values,
    requestId: crypto.randomUUID(),
  }
  try {
    return await runArtifactAction(input)
  } catch (error) {
    if (error instanceof ApiError && error.status < 500) {
      if (error.status === 403) return "unavailable"
      return error.status === 429 ? "limited" : "failed"
    }
    // The answer was lost. The same request ID finds the run, if one was started.
    return runArtifactAction(input).catch((): ArtifactActionStatus => "unknown")
  }
}

function statusAtStart(status: ArtifactActionResult["status"]): ArtifactActionStatus {
  switch (status) {
    case "done":
    case "unavailable":
    case "limited":
      return status
    case "declined":
      return "cancelled"
    case "failed":
    case "no_result":
      return "failed"
    case "running":
    case "awaiting_approval":
      return "unknown"
  }
}

class DialogBoundary extends Component<
  { children: ReactNode; onError: () => void },
  { failed: boolean }
> {
  override state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  override componentDidCatch() {
    this.props.onError()
  }

  override render() {
    return this.state.failed ? null : this.props.children
  }
}
