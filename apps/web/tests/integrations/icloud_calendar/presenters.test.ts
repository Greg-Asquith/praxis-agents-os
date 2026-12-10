// apps/web/tests/integrations/icloud_calendar/presenters.test.ts

import { createElement, type ReactNode } from "react"
import { renderToStaticMarkup } from "react-dom/server"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { describe, expect, it, vi } from "vitest"

import type { ApprovalField } from "@/components/tool-ui/approval-card"

import type { ToolActivity } from "@/integrations/contract"
import { parseEvents } from "@/integrations/icloud_calendar/lib/events"
import {
  icloudCalendarListEventsPresenter,
  icloudCalendarReadEventPresenter,
} from "@/integrations/icloud_calendar/presenters/events"
import { icloudCalendarCreateEventPresenter } from "@/integrations/icloud_calendar/presenters/writes"

const NODE = (content: string) => ({
  node: "praxis_untrusted" as const,
  source_kind: "icloud_event",
  source_ref: "weekly",
  content,
})

const EVENT = {
  reference: {
    version: 1,
    entity_kind: "icloud_event",
    label: "iCloud event",
    calendar_id: "/1234567890/calendars/home/",
    href: "/1234567890/calendars/home/weekly.ics",
    uid: "weekly",
    recurrence_id: "20270329T124500Z",
  },
  subject: NODE("Weekly planning"),
  start: "2027-03-29T13:45:00+01:00",
  end: "2027-03-29T14:45:00+01:00",
  event_time_zone: "Europe/London",
  is_all_day: false,
  is_floating: false,
  location: NODE("Studio"),
  organizer: { name: NODE("Dana"), address: NODE("dana@example.com") },
  attendee_count: 1,
  is_recurring: true,
  status: "confirmed",
  sensitivity: "public",
}

const HOLIDAY = {
  ...EVENT,
  reference: { ...EVENT.reference, href: "/1234567890/calendars/home/holiday.ics", uid: "holiday" },
  subject: NODE("Bank holiday"),
  start: "2027-03-29",
  end: "2027-03-30",
  event_time_zone: null,
  is_all_day: true,
  is_recurring: false,
}

describe("iCloud Calendar tool presenters", () => {
  it("reads times as list-zone wall clock and all-day events by date", () => {
    const parsed = parseEvents({ events: [HOLIDAY, EVENT], count: 2, time_zone: "Europe/London" })

    expect(parsed?.events.map((event) => [event.start, event.end])).toEqual([
      ["2027-03-29T00:00:00", "2027-03-30T00:00:00"],
      ["2027-03-29T13:45:00", "2027-03-29T14:45:00"],
    ])
  })

  it("renders listed events", () => {
    const html = render(
      icloudCalendarListEventsPresenter.render(
        props("icloud_calendar_list_events", {
          events: [HOLIDAY, EVENT],
          count: 2,
          time_zone: "Europe/London",
        })
      )
    )

    expect(html).toContain("Weekly planning")
    expect(html).not.toContain("praxis_untrusted")
  })

  it("renders a read event with its description", () => {
    const html = render(
      icloudCalendarReadEventPresenter.render(
        props("icloud_calendar_read_event", {
          ...EVENT,
          time_zone: "Europe/London",
          body: NODE("Bring the roadmap."),
          truncated: false,
          attendees: [
            { name: NODE("Dana"), address: NODE("dana@example.com"), status: "accepted" },
          ],
          recurrence_summary: "Every week, 20 times",
          url: null,
        })
      )
    )

    expect(html).toContain("Bring the roadmap.")
  })
})

describe("iCloud Calendar write approvals", () => {
  it("offers All Day without Outlook's Teams and Show As options", () => {
    const field = (key: string, format: ApprovalField["format"]): ApprovalField => ({
      key,
      label: key,
      format,
      secondary: false,
      editable: true,
      min_rows: 0,
      options: [],
      placeholder: "",
    })
    const html = render(
      icloudCalendarCreateEventPresenter.render({
        activity: {
          id: "create",
          kind: "call",
          name: "icloud_calendar_create_event",
          status: "awaiting_approval",
          args: {
            subject: "Quarterly plan",
            start: "2026-11-18T09:00:00",
            end: "2026-11-18T10:00:00",
            time_zone: "Europe/London",
            attendees: ["dana@example.com"],
            calendar: null,
            _calendar_choice: false,
          },
        },
        approvalDecision: {
          decision: { decision: "pending", edits: {}, message: "" },
          disabled: false,
          error: null,
          onDecisionChange: vi.fn(),
          onRetry: vi.fn(),
          pendingCount: 1,
          submitting: false,
        },
        compact: false,
        defaultOpen: true,
        live: false,
        providerKey: "icloud_calendar",
        ui: {
          icon: "icloud_calendar",
          running_label: "",
          completed_label: "",
          failed_label: "",
          approval_title: "",
          approval_prompt: "",
          approve_label: "",
          arg_fields: [
            field("subject", "text"),
            field("start", "datetime"),
            field("end", "datetime"),
            field("attendees", "list"),
            field("is_all_day", "boolean"),
          ],
          result_fields: [],
        },
      })
    )

    expect(html).toContain("icloud-calendar-create-all-day")
    expect(html).not.toContain("icloud-calendar-create-online")
    expect(html).not.toContain("icloud-calendar-create-show-as")
  })
})

function props(name: string, data: unknown) {
  const activity: ToolActivity = {
    id: `${name}-1`,
    kind: "result",
    name,
    status: "completed",
    args: {},
    result: {
      results: [
        {
          provider_key: "icloud_calendar",
          display_name: "Home",
          external_id: "/1234567890/calendars/home/",
          status: "success",
          data,
          error_message: null,
        },
      ],
    },
  }
  return {
    activity,
    compact: false,
    defaultOpen: true,
    live: false,
    providerKey: "icloud_calendar",
  }
}

function render(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } })
  return renderToStaticMarkup(
    createElement(QueryClientProvider, { client }, createElement("div", null, node))
  )
}
