// apps/web/src/features/audit/components/audit-outcome.tsx

import { Badge } from "@/components/ui/badge"
import type { AuditEventPresentation } from "@/features/audit/audit-event-presentation"

export function AuditOutcome({ view }: { view: AuditEventPresentation }) {
  return <Badge variant={view.outcomeTone}>{view.outcome}</Badge>
}
