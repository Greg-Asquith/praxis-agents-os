// apps/web/src/integrations/icloud_calendar/presenters/events.tsx

import {
  ICloudEventDetailView,
  ICloudEventList,
} from "@/integrations/icloud_calendar/components/event"
import { parseEventDetail, parseEvents } from "@/integrations/icloud_calendar/lib/events"
import { listEventsDetails } from "@/integrations/icloud_calendar/lib/tool-details"
import { icloudCalendarProvider } from "@/integrations/icloud_calendar/provider"
import { defineIntegrationReadPresenter } from "@/integrations/read-presenter"

export const icloudCalendarListEventsPresenter = defineIntegrationReadPresenter(
  icloudCalendarProvider,
  {
    ariaLabel: "List iCloud Events results",
    details: listEventsDetails,
    emptyLabel: "No calendars were checked.",
    heading: "List iCloud Events",
    parseResult: parseEvents,
    progressLabel: "Listing events…",
    render: (result, entry) => (
      <ICloudEventList ariaLabel={`Events in ${entry.displayName}`} events={result.events} />
    ),
    tool: "icloud_calendar_list_events",
  }
)

export const icloudCalendarReadEventPresenter = defineIntegrationReadPresenter(
  icloudCalendarProvider,
  {
    ariaLabel: "Read iCloud Event results",
    emptyLabel: "No calendar returned this event.",
    heading: "Read iCloud Event",
    parseResult: parseEventDetail,
    progressLabel: "Reading event…",
    render: (event) => <ICloudEventDetailView event={event} />,
    tool: "icloud_calendar_read_event",
  }
)
