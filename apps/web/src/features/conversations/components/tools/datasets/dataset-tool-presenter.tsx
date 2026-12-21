// apps/web/src/features/conversations/components/tools/datasets/dataset-tool-presenter.tsx

import {
  datasetToolResult,
  isDatasetToolName,
} from "@/features/conversations/components/tools/datasets/dataset-tool-result"
import { DatasetToolRow } from "@/features/conversations/components/tools/datasets/dataset-tool-row"
import type { ToolActivity } from "@/features/conversations/message-parts"
import type { ToolRowPresenter } from "@/integrations/contract"

export const datasetToolPresenter: ToolRowPresenter = {
  key: "dataset-tools",
  matches: datasetToolRowMatches,
  render: ({ activity, defaultOpen }) => (
    <DatasetToolRow activity={activity} defaultOpen={defaultOpen} />
  ),
}

function datasetToolRowMatches(activity: ToolActivity) {
  if (!isDatasetToolName(activity.name)) return false
  if (activity.status === "completed") {
    return datasetToolResult(activity.name, activity.result) !== null
  }
  return activity.status === "running" || activity.status === "failed"
}
