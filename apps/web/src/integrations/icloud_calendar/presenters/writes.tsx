// apps/web/src/integrations/icloud_calendar/presenters/writes.tsx

import { CalendarEventOptions } from "@/components/tool-ui/calendar/calendar-event-options"
import { defineCalendarWriteVariant } from "@/integrations/calendar-write-presenter"
import { createEventFields, eventWriteRows } from "@/integrations/calendar-writes"
import {
  icloudCancelArgs,
  icloudCreateEventArgs,
  icloudUpdateEventArgs,
  validateICloudCreateEventArgs,
  validateICloudUpdateEventArgs,
} from "@/integrations/icloud_calendar/lib/write-args"
import { icloudCalendarWrites } from "@/integrations/icloud_calendar/provider"
import { createIntegrationWritePresenter } from "@/integrations/write-presenter"

const HIDDEN = new Set(["is_all_day"])
const CHECK = "Check the event in Apple Calendar before trying again."

export const icloudCalendarCreateEventPresenter = createIntegrationWritePresenter({
  variants: {
    icloud_calendar_create_event: defineCalendarWriteVariant(icloudCalendarWrites, {
      approveLabel: "Approve & Send",
      copy: { check: CHECK, effect: "created", object: "event", verb: "Create" },
      details: eventWriteRows,
      parseArgs: icloudCreateEventArgs,
      prompt: "iCloud emails an invitation to every attendee when you approve.",
      renderSummary: (value, fallback, onFieldEdit, disabled, controls) => {
        const args = icloudCreateEventArgs(value) ?? fallback
        return (
          <CalendarEventOptions
            allDay={args.allDay}
            disabled={disabled || controls.decision.decision !== "pending"}
            id="icloud-calendar-create"
            onChange={(_key, next) => {
              onFieldEdit("is_all_day", next)
            }}
          />
        )
      },
      validateArgs: validateICloudCreateEventArgs,
      visibleFields: (fields, args) => createEventFields(fields, args, HIDDEN),
      view: (args) => ({
        note: args?.attendees.length ? "iCloud emailed an invitation to every attendee." : null,
        rows: eventWriteRows(args),
        subject: args?.title ?? null,
        titles: {
          applied: "Event created",
          failed: "Event not created",
          unverified: "Event not confirmed",
        },
      }),
    }),
  },
})

export const icloudCalendarUpdateEventPresenter = createIntegrationWritePresenter({
  variants: {
    icloud_calendar_update_event: defineCalendarWriteVariant(icloudCalendarWrites, {
      approveLabel: "Approve & Send",
      copy: { check: CHECK, effect: "updated", object: "event", verb: "Update" },
      details: eventWriteRows,
      parseArgs: icloudUpdateEventArgs,
      prompt: "iCloud emails attendees the update when you approve.",
      validateArgs: validateICloudUpdateEventArgs,
      view: (args) => ({
        note: "iCloud emailed any attendees the update.",
        rows: eventWriteRows(args),
        subject: args?.title ?? null,
        titles: {
          applied: "Event updated",
          failed: "Event not updated",
          unverified: "Update not confirmed",
        },
      }),
    }),
  },
})

export const icloudCalendarCancelEventPresenter = createIntegrationWritePresenter({
  variants: {
    icloud_calendar_cancel_event: defineCalendarWriteVariant(icloudCalendarWrites, {
      approveLabel: "Approve & Cancel",
      copy: {
        check: CHECK,
        destructive: true,
        effect: "cancelled",
        object: "event",
        verb: "Cancel",
      },
      details: () => [],
      parseArgs: icloudCancelArgs,
      prompt:
        "iCloud emails attendees the cancellation when you approve. An event with no attendees is deleted.",
      view: (_args, result) => ({
        note:
          result.action === "deleted"
            ? "The event had no attendees, so it was deleted."
            : "iCloud emailed attendees the cancellation.",
        rows: [],
        subject: null,
        titles: {
          applied: result.action === "deleted" ? "Event deleted" : "Event cancelled",
          failed: "Event not cancelled",
          unverified: "Cancellation not confirmed",
        },
      }),
    }),
  },
})
