// apps/web/src/integrations/icloud_calendar/lib/write-results.ts

import type { MessageOutcome } from "@/components/tool-ui/message-outcome"
import {
  icloudEventReference,
  type ICloudEventReference,
} from "@/integrations/icloud_calendar/lib/write-args"
import { isNullableString, isOneOf, isRecord } from "@/lib/guards"

export type ICloudCalendarWriteResult = {
  action: string
  detail: string | null
  event: ICloudEventReference | null
  outcome: MessageOutcome
}

const OUTCOMES: ReadonlySet<MessageOutcome> = new Set(["applied", "failed", "unverified"])

// Applied results must name the event.
export function icloudCalendarWriteResult(value: unknown): ICloudCalendarWriteResult | null {
  if (!isRecord(value) || !isOneOf(OUTCOMES, value["outcome"])) return null
  const event = value["event"] ?? null
  const detail = value["detail"] ?? null
  if (
    (event === null ? value["outcome"] === "applied" : !icloudEventReference(event)) ||
    typeof value["action"] !== "string" ||
    !isNullableString(detail)
  ) {
    return null
  }
  return {
    action: value["action"],
    detail,
    event: icloudEventReference(event),
    outcome: value["outcome"],
  }
}
