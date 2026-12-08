// apps/web/src/features/audit/api/list-audit-events.ts

import { keepPreviousData, queryOptions, useQuery } from "@tanstack/react-query"

import type { AuditEventsListResponse } from "@/features/audit/types"
import { createWorkspaceScopedQueryKeys } from "@/lib/workspace"
import { apiRequest } from "@/lib/api/client"

export type ListAuditEventsParams = {
  actorKind?: "person" | "agent" | "automatic" | undefined
  actorUserId?: string | undefined
  hideRoutineAutomatic?: boolean | undefined
  limit?: number | undefined
  needsAttention?: boolean | undefined
  offset?: number | undefined
  occurredAfter?: string | undefined
  occurredBefore?: string | undefined
  search?: string | undefined
  systemOnly?: boolean | undefined
  toolProvider?: string | undefined
}

export const auditEventsQueryKeys = createWorkspaceScopedQueryKeys("audit-events")

async function listAuditEvents({
  actorKind,
  actorUserId,
  hideRoutineAutomatic,
  limit = 50,
  needsAttention,
  offset = 0,
  occurredAfter,
  occurredBefore,
  search,
  systemOnly,
  toolProvider,
}: ListAuditEventsParams = {}) {
  return apiRequest<AuditEventsListResponse>("/audit-events/", {
    query: {
      actor_kind: actorKind,
      actor_user_id: actorUserId,
      hide_routine_automatic: hideRoutineAutomatic,
      limit,
      needs_attention: needsAttention,
      offset,
      occurred_after: toApiDateTime(occurredAfter),
      occurred_before: toApiDateTime(occurredBefore),
      search,
      system_only: systemOnly,
      tool_provider: toolProvider,
    },
  })
}

export function auditEventsQueryOptions(params: ListAuditEventsParams = {}) {
  return queryOptions({
    queryKey: auditEventsQueryKeys.list(params),
    queryFn: () => listAuditEvents(params),
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  })
}

export function useAuditEventsQuery(params: ListAuditEventsParams = {}) {
  return useQuery(auditEventsQueryOptions(params))
}

function toApiDateTime(value: string | undefined) {
  return value ? new Date(value).toISOString() : undefined
}
