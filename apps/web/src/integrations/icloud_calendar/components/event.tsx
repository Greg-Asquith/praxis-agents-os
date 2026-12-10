// apps/web/src/integrations/icloud_calendar/components/event.tsx

import { LockIcon, RepeatIcon } from "lucide-react"

import {
  CalendarEventList,
  CalendarEventTime,
  type CalendarEventItem,
} from "@/components/tool-ui/calendar/calendar-event-list"
import { DetailList } from "@/components/tool-ui/detail-list"
import { ExternalContent } from "@/components/tool-ui/external-content"
import { Badge } from "@/components/ui/badge"
import {
  RESPONSE_LABELS,
  type ICloudEvent,
  type ICloudEventDetail,
} from "@/integrations/icloud_calendar/lib/events"
import { pluralize } from "@/lib/format"

function EventBadges({ event }: { event: ICloudEvent }) {
  return (
    <>
      {event.status === "cancelled" ? <Badge variant="destructive">Cancelled</Badge> : null}
      {event.status === "tentative" ? <Badge variant="outline">Tentative</Badge> : null}
      {event.recurring ? (
        <Badge variant="outline">
          <RepeatIcon />
          Repeats
        </Badge>
      ) : null}
      {event.private ? (
        <Badge variant="outline">
          <LockIcon />
          Private
        </Badge>
      ) : null}
    </>
  )
}

function calendarEventItem(event: ICloudEvent): CalendarEventItem {
  return {
    allDay: event.allDay,
    badges: <EventBadges event={event} />,
    end: event.end,
    key: event.key,
    location: event.location,
    start: event.start,
    timeZone: event.timeZone,
    title: event.subject,
  }
}

export function ICloudEventList({
  ariaLabel,
  events,
}: {
  ariaLabel: string
  events: ICloudEvent[]
}) {
  return (
    <CalendarEventList
      ariaLabel={ariaLabel}
      emptyLabel="No events in this time window."
      events={events.map(calendarEventItem)}
    />
  )
}

export function ICloudEventDetailView({ event }: { event: ICloudEventDetail }) {
  return (
    <article className="grid min-w-0 gap-3">
      <header className="grid min-w-0 gap-1 border-b pb-3">
        <h3 className="text-sm font-medium wrap-break-word">{event.subject || "(No subject)"}</h3>
        <CalendarEventTime event={calendarEventItem(event)} />
        <div className="mt-1 flex min-w-0 flex-wrap gap-1.5">
          <EventBadges event={event} />
        </div>
      </header>
      <DetailList
        items={[
          ...(event.organizer ? [{ label: "Organiser", value: event.organizer }] : []),
          ...(event.location ? [{ label: "Location", value: event.location }] : []),
          ...(event.recurrence ? [{ label: "Repeats", value: event.recurrence }] : []),
          {
            label: `${String(event.attendeeCount)} ${pluralize(event.attendeeCount, "Attendee")}`,
            value:
              event.attendees
                .map((attendee) => {
                  const status = RESPONSE_LABELS[attendee.status]
                  return status ? `${attendee.label} (${status})` : attendee.label
                })
                .join("\n") || "No attendees",
          },
        ]}
      />
      {event.body ? (
        <ExternalContent label="Event description" showSource={false} value={event.body} />
      ) : null}
      {event.truncated ? (
        <p className="text-muted-foreground text-xs">The description was shortened.</p>
      ) : null}
    </article>
  )
}
