// apps/web/tests/features/knowledge/components/integration-folder-import-model.test.ts

import { describe, expect, it } from "vitest"

import { finishedContainerImportJobIds } from "@/features/knowledge/components/integration-folder-import-model"
import type { AppNotification } from "@/features/notifications/types"

function notification(payload: unknown): AppNotification {
  return {
    action_taken: null,
    actioned_at: null,
    actions: [],
    body: null,
    created_at: "2026-12-01T10:00:00Z",
    id: "notification-1",
    notification_type: "kb_folder_import_finished",
    payload,
    read_at: null,
    source: "knowledge_base",
    title: "Folder import finished",
  }
}

describe("finishedContainerImportJobIds", () => {
  it("finishes only the imports a notification names, whatever the payload holds", () => {
    const running = [
      { jobId: "job-1", title: "Policies" },
      { jobId: "job-2", title: "Contracts" },
    ]

    expect(
      finishedContainerImportJobIds(running, [
        notification({ job_id: "job-2", imported: 3 }),
        notification({ job_id: "job-9" }),
        notification(null),
        notification({ job_id: 7 }),
      ])
    ).toEqual(new Set(["job-2"]))
  })
})
