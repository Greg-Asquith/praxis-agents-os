// apps/web/src/integrations/gmail/lib/tool-details.ts

import type { FanOutDetail } from "@/components/tool-ui/fan-out-shell"
import { compactDetails, numberArg, stringArg } from "@/integrations/tool-details"

export function gmailSearchDetails(args: unknown): FanOutDetail[] {
  const query = stringArg(args, "query")
  const limit = numberArg(args, "limit") ?? 10
  return compactDetails([
    query ? { label: "Search", value: query } : null,
    { label: "Results", value: `Up to ${String(limit)} messages` },
  ])
}
