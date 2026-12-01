// apps/web/src/features/knowledge/components/source-sync-status.ts

import type { KbSourceSyncStatus } from "@/features/knowledge/types"

const PRESENTATIONS = {
  pending: { label: "Sync Pending", variant: "secondary" },
  ready: { label: "Synced", variant: "success" },
  error: { label: "Refresh Failed", variant: "destructive" },
  unavailable: { label: "Source Unavailable", variant: "warning" },
  disconnected: { label: "Connection Unavailable", variant: "outline" },
} satisfies Record<
  KbSourceSyncStatus,
  { label: string; variant: "destructive" | "outline" | "secondary" | "success" | "warning" }
>

export function sourceSyncPresentation(status: KbSourceSyncStatus) {
  return PRESENTATIONS[status]
}
