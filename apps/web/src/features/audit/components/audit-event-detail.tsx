// apps/web/src/features/audit/components/audit-event-detail.tsx

import { Link } from "@tanstack/react-router"
import { ChevronDownIcon, MessageSquareIcon, XIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  Popover,
  PopoverContent,
  PopoverDescription,
  PopoverHeader,
  PopoverTitle,
} from "@/components/ui/popover"
import { JsonBlock } from "@/features/conversations/components/tool-rows/tool-call-content-blocks"
import { useAuditEventQuery } from "@/features/audit/api/get-audit-event"
import {
  presentAuditEvent,
  type AuditEventPresentation,
  type AuditPresentationContext,
} from "@/features/audit/audit-event-presentation"
import { AuditOutcome } from "@/features/audit/components/audit-outcome"
import { IntegrationOperationDetail } from "@/features/audit/components/integration-operation-detail"
import { parseIntegrationOperationDetail } from "@/features/audit/operation-detail"
import type { AuditEvent } from "@/features/audit/types"
import { getErrorMessage } from "@/lib/api/errors"
import { formatDateTime, titleCaseToken } from "@/lib/format"
import { cn } from "@/lib/utils"

export function AuditEventDetail({
  eventId,
  onClose,
  presentationContext,
}: {
  eventId: string | null
  onClose: () => void
  presentationContext: AuditPresentationContext
}) {
  const eventQuery = useAuditEventQuery(eventId)
  const event = eventQuery.data ?? null
  const view = event ? presentAuditEvent(event, presentationContext) : null

  return (
    <Popover
      open={eventId !== null}
      onOpenChange={(open) => {
        if (!open) {
          onClose()
        }
      }}
    >
      <PopoverContent
        backdrop
        centered
        className="max-h-[calc(100dvh-4rem)] w-[min(44rem,calc(100vw-2rem))] gap-0 p-0"
      >
        <PopoverHeader className="border-b p-4 pr-12">
          <PopoverTitle className="text-base wrap-break-word">
            {view?.what ?? "Event Details"}
          </PopoverTitle>
          <PopoverDescription>
            {event && view
              ? `${view.who} · ${formatDateTime(event.occurred_at)}`
              : "Loading event details"}
          </PopoverDescription>
        </PopoverHeader>
        <Button
          aria-label="Close details"
          className="absolute top-3 right-3"
          onClick={onClose}
          size="icon-sm"
          variant="ghost"
        >
          <XIcon />
        </Button>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-4">
          {event && view ? (
            <AuditEventFields event={event} view={view} />
          ) : (
            <p className="text-muted-foreground text-sm">
              {eventQuery.isError ? getErrorMessage(eventQuery.error) : "Loading event details."}
            </p>
          )}
        </div>
      </PopoverContent>
    </Popover>
  )
}

function AuditEventFields({ event, view }: { event: AuditEvent; view: AuditEventPresentation }) {
  const args = event.details["args"]
  const operationDetail = event.details["operation_detail"]
  const hasOperationDetail = parseIntegrationOperationDetail(operationDetail) !== null

  return (
    <div className="flex flex-col gap-5">
      {hasOperationDetail ? (
        <IntegrationOperationDetail eventId={event.id} value={operationDetail} />
      ) : (
        <OutcomeNotice event={event} view={view} />
      )}
      <dl className="grid gap-3 sm:grid-cols-2">
        <DetailField label="When" value={formatDateTime(event.occurred_at, "long", "medium")} />
        <DetailField label="Who" value={view.who} />
        {view.isAgent ? (
          <DetailField label="Started By" value={view.startedBy ?? "Not recorded"} />
        ) : null}
        <DetailField label="App" value={view.app} />
        <div className="min-w-0">
          <dt className="text-muted-foreground text-xs">Outcome</dt>
          <dd className="mt-1 text-sm">
            <AuditOutcome view={view} />
          </dd>
        </div>
      </dl>
      {event.conversation_id ? (
        <Button
          className="self-start"
          render={
            <Link
              to="/conversations/$conversationId"
              params={{ conversationId: event.conversation_id }}
            />
          }
          size="sm"
          variant="outline"
        >
          <MessageSquareIcon data-icon="inline-start" />
          Open Conversation
        </Button>
      ) : null}
      <details className="group min-w-0 rounded-lg border">
        <summary className="focus-visible:ring-ring flex cursor-pointer list-none items-center justify-between gap-3 rounded-lg px-3.5 py-3 text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-offset-2 [&::-webkit-details-marker]:hidden">
          Technical Details
          <ChevronDownIcon
            aria-hidden="true"
            className="text-muted-foreground size-4 transition-transform group-open:rotate-180"
          />
        </summary>
        <div className="min-w-0 space-y-4 border-t p-3.5">
          <dl className="grid gap-3 sm:grid-cols-2">
            <DetailField label="Recorded Summary" value={event.summary} />
            <DetailField label="Action" value={titleCaseToken(event.action, event.action)} />
            <DetailField
              label="Resource"
              value={[titleCaseToken(event.resource_type, event.resource_type), event.resource_id]
                .filter(Boolean)
                .join(" ")}
            />
            {event.tool_name ? <DetailField label="Tool" value={event.tool_name} mono /> : null}
            {event.actor_user_id ? (
              <DetailField label="Actor User ID" value={event.actor_user_id} mono />
            ) : null}
            {event.requested_by_user_id ? (
              <DetailField label="Requested By" value={event.requested_by_user_id} mono />
            ) : null}
            {event.request_id ? (
              <DetailField label="Request ID" value={event.request_id} mono />
            ) : null}
            {event.ip_address ? <DetailField label="IP Address" value={event.ip_address} /> : null}
            {event.user_agent ? <DetailField label="User Agent" value={event.user_agent} /> : null}
            <DetailField label="Recorded" value={formatDateTime(event.created_at)} />
          </dl>
          {args === undefined ? null : <JsonBlock label="Arguments" value={args} />}
          <JsonBlock label="Raw Event Data" value={event.details} />
        </div>
      </details>
    </div>
  )
}

// Says why an event without item-level evidence did not finish cleanly.
function OutcomeNotice({ event, view }: { event: AuditEvent; view: AuditEventPresentation }) {
  if (view.outcomeTone !== "destructive" && view.outcomeTone !== "warning") {
    return null
  }
  const denialReason = event.details["denial_reason"]
  const errorCode = event.details["error_code"]
  const reason =
    typeof denialReason === "string" && denialReason
      ? `Reason given: ${denialReason}`
      : event.status === "unverified"
        ? `The change was sent, but its result could not be confirmed. Check it in ${view.app}.`
        : typeof errorCode === "string" && errorCode
          ? titleCaseToken(errorCode, errorCode)
          : null

  return (
    <div
      className={cn(
        "rounded-lg border p-3 text-sm",
        view.outcomeTone === "destructive"
          ? "border-destructive/30 bg-destructive/10"
          : "border-warning/40 bg-warning/15"
      )}
    >
      <p className="font-medium">{view.outcome}</p>
      {reason ? <p className="mt-1 wrap-break-word">{reason}</p> : null}
    </div>
  )
}

function DetailField({
  label,
  mono = false,
  value,
}: {
  label: string
  mono?: boolean
  value: string
}) {
  return (
    <div className="min-w-0">
      <dt className="text-muted-foreground text-xs">{label}</dt>
      <dd className={mono ? "mt-1 font-mono text-xs break-all" : "mt-1 text-sm wrap-break-word"}>
        {value}
      </dd>
    </div>
  )
}
