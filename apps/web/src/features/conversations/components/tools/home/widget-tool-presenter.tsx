// apps/web/src/features/conversations/components/tools/home/widget-tool-presenter.tsx

import { WidgetToolRow } from "@/features/conversations/components/tools/home/widget-tool-row"
import {
  CREATE_WIDGET_TOOL_NAME,
  SET_WIDGET_DATA_TOOL_NAME,
  UPDATE_WIDGET_TOOL_NAME,
  widgetToolResult,
} from "@/features/conversations/native-tools/widget-tools"
import type { ToolRowPresenter } from "@/integrations/contract"

const TOOL_NAMES = new Set([
  CREATE_WIDGET_TOOL_NAME,
  UPDATE_WIDGET_TOOL_NAME,
  SET_WIDGET_DATA_TOOL_NAME,
])

export const widgetToolPresenter: ToolRowPresenter = {
  key: "widget-tools",
  matches: ({ name, result, status }) =>
    TOOL_NAMES.has(name) && (status !== "completed" || widgetToolResult(result) !== null),
  render: ({ activity, defaultOpen }) => (
    <WidgetToolRow activity={activity} defaultOpen={defaultOpen} />
  ),
}
