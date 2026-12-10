// apps/web/src/integrations/icloud_mail/lib/tool-details.ts

import type { FanOutDetail } from "@/components/tool-ui/fan-out-shell"
import {
  booleanArg,
  compactDetails,
  numberArg,
  stringArg,
  stringDetail,
} from "@/integrations/tool-details"

export function icloudSearchDetails(args: unknown): FanOutDetail[] {
  return compactDetails([
    stringDetail(args, "text", "Search"),
    stringDetail(args, "sender", "From"),
    stringDetail(args, "recipient", "To"),
    stringDetail(args, "subject", "Subject"),
    { label: "Folder", value: stringArg(args, "folder") ?? "Inbox" },
    stringDetail(args, "since", "Since"),
    stringDetail(args, "before", "Before"),
    booleanArg(args, "unread_only") ? { label: "Unread Only", value: "Yes" } : null,
    { label: "Results", value: `Up to ${String(numberArg(args, "limit") ?? 10)} messages` },
  ])
}
