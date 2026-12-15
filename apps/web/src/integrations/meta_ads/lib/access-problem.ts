// apps/web/src/integrations/meta_ads/lib/access-problem.ts

import { appConfig } from "@/integrations/contract"
import { isNonEmptyString, isRecord } from "@/lib/guards"

const FIXERS: Record<string, string> = {
  operator: "You",
  connection_owner: `The owner of the Meta connection in ${appConfig.shortName}`,
  business_admin: "Your Meta business administrator",
}

export type AccessProblem = {
  message: string
  // Confirmed when Meta or discovery said so; possible when the cause is a likely reading.
  confirmed: boolean
  fixer: string
  details: { label: string; value: string }[]
}

/** Reads the first access problem the server found while preparing the card, if any. */
export function parseAccessProblem(value: unknown): AccessProblem | null {
  if (!isRecord(value) || !isNonEmptyString(value["message"])) return null
  const fixer = value["fixer"]
  const details = [
    { label: "Check", value: value["operation"] },
    { label: "Meta Code", value: value["code"] },
    { label: "Meta Subcode", value: value["subcode"] },
    { label: "Reference", value: value["trace"] },
  ].flatMap(({ label, value: detail }) =>
    typeof detail === "string" || typeof detail === "number"
      ? [{ label, value: String(detail) }]
      : []
  )
  return {
    message: value["message"],
    confirmed: value["certainty"] !== "possible",
    fixer: typeof fixer === "string" && Object.hasOwn(FIXERS, fixer) ? (FIXERS[fixer] ?? "") : "",
    details,
  }
}
