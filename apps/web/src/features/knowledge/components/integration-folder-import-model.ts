// apps/web/src/features/knowledge/components/integration-folder-import-model.ts

import type {
  KbRunningContainerImport,
  KbSyncedContainer,
  KbSyncedContainerStatus,
} from "@/features/knowledge/types"
import type { AppNotification } from "@/features/notifications/types"
import { isNonEmptyString, isRecord } from "@/lib/guards"

// Any notification that names the job ends the wait.
export function finishedContainerImportJobIds(
  running: readonly KbRunningContainerImport[],
  notifications: readonly AppNotification[]
): Set<string> {
  const reported = new Set(
    notifications.flatMap((notification) => {
      const jobId = isRecord(notification.payload) ? notification.payload["job_id"] : null
      return isNonEmptyString(jobId) ? [jobId] : []
    })
  )
  return new Set(running.map((item) => item.jobId).filter((jobId) => reported.has(jobId)))
}

export function runningContainerImportsLabel(running: readonly KbRunningContainerImport[]) {
  const [first] = running
  if (first === undefined) {
    return null
  }
  return running.length === 1
    ? `Importing “${first.title}”. Documents appear here as they are added.`
    : `Importing ${String(running.length)} folders. Documents appear here as they are added.`
}

const SYNC_PROBLEMS = {
  access_lost: {
    help: "This folder can't be reached through your connected account.",
    label: "Folder Unavailable",
    variant: "warning",
  },
  disconnected: {
    help: "Reconnect your account to keep adding new files.",
    label: "Connection Unavailable",
    variant: "outline",
  },
  write_access: {
    help: "You can no longer add documents in this workspace.",
    label: "Can't Add Documents",
    variant: "warning",
  },
  failed: {
    help: "The last check didn't finish. The next check tries again.",
    label: "Check Failed",
    variant: "destructive",
  },
} satisfies Record<
  Exclude<KbSyncedContainerStatus, "ready">,
  { help: string; label: string; variant: "destructive" | "outline" | "warning" }
>

// A folder that is syncing normally has nothing to report.
export function syncedContainerProblem(status: KbSyncedContainerStatus) {
  return status === "ready" ? null : SYNC_PROBLEMS[status]
}

// A check the person asked for is running until the folder's last check time moves on.
export function syncedContainersBeingChecked(
  containers: readonly KbSyncedContainer[],
  requested: Readonly<Record<string, string | null>>
): Set<string> {
  return new Set(
    containers
      .filter(
        (container) =>
          container.id in requested && requested[container.id] === container.last_checked_at
      )
      .map((container) => container.id)
  )
}
