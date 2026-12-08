// apps/web/src/features/conversations/components/tools/brand/brand-kit-presenter.tsx

import { BrandKitRow } from "@/features/conversations/components/tools/brand/brand-kit-row"
import {
  GET_BRAND_KIT_TOOL_NAME,
  USE_BRAND_KIT_TOOL_NAME,
  brandKitToolResult,
} from "@/features/conversations/native-tools/brand-kit-tools"
import type { ToolRowPresenter } from "@/integrations/contract"

// Pending, failed, and malformed calls fall through to the default row.
export const brandKitPresenter: ToolRowPresenter = {
  key: "brand-kit",
  matches: (activity) =>
    (activity.name === GET_BRAND_KIT_TOOL_NAME || activity.name === USE_BRAND_KIT_TOOL_NAME) &&
    activity.status === "completed" &&
    brandKitToolResult(activity.result) !== null,
  render: ({ activity, defaultOpen }) => {
    const result = brandKitToolResult(activity.result)
    return result ? (
      <BrandKitRow
        defaultOpen={defaultOpen}
        isUse={activity.name === USE_BRAND_KIT_TOOL_NAME}
        result={result}
      />
    ) : null
  },
}
