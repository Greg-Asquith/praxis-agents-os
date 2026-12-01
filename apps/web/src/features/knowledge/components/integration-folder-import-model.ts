// apps/web/src/features/knowledge/components/integration-folder-import-model.ts

import type { KbRunningContainerImport } from "@/features/knowledge/types"
import type { AppNotification } from "@/features/notifications/types"
import { isNonEmptyString, isRecord } from "@/lib/guards"

// Any notification about the job ends the wait, including the generic one for a failed job.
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
