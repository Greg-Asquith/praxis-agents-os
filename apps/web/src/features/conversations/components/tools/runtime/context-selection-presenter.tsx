// apps/web/src/features/conversations/components/tools/runtime/context-selection-presenter.tsx

import {
  AvailableContextRow,
  SelectedContextRow,
} from "@/features/conversations/components/tools/runtime/context-selection-row"
import {
  LIST_AVAILABLE_CONTEXT_TOOL_NAME,
  SET_ACTIVE_CONTEXT_TOOL_NAME,
  availableContextFilters,
  availableContextResult,
  selectedContextResult,
} from "@/features/conversations/native-tools/context-selection"
import type { ToolRowPresenter } from "@/integrations/contract"

// Running, failed, and malformed calls fall through to the default row.
export const contextSelectionPresenters: ToolRowPresenter[] = [
  {
    key: "selected-context",
    matches: (activity) =>
      activity.name === SET_ACTIVE_CONTEXT_TOOL_NAME &&
      activity.status === "completed" &&
      selectedContextResult(activity.result) !== null,
    render: ({ activity, defaultOpen }) => {
      const result = selectedContextResult(activity.result)
      return result ? <SelectedContextRow defaultOpen={defaultOpen} result={result} /> : null
    },
  },
  {
    key: "available-context",
    matches: (activity) =>
      activity.name === LIST_AVAILABLE_CONTEXT_TOOL_NAME &&
      activity.status === "completed" &&
      availableContextResult(activity.result) !== null,
    render: ({ activity, defaultOpen }) => {
      const result = availableContextResult(activity.result)
      return result ? (
        <AvailableContextRow
          defaultOpen={defaultOpen}
          filters={availableContextFilters(activity.args)}
          result={result}
        />
      ) : null
    },
  },
]
