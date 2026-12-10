<!-- docs/implementation/integrations/icloud-calendar.md -->

# iCloud Calendar

iCloud Calendar is a personal, read-only provider. Each person connects with
their Apple Account email and an app-specific password, chooses which
calendars agents can see, and agents list and read events. Backend paths are
relative to `apps/api/`; frontend paths to `apps/web/`. Plan:
[370](../../plans/apple/370-icloud-calendar.md).

## Connection

- `integrations/icloud_calendar/` declares `owner_scope="user"`,
  `auth_modes=("api_key",)`, and `required_form_fields=("account",
  "app_password")`, so it uses the personal pasted-secret flow in the
  [integration guide](README.md#connection-credentials), like
  [iCloud Mail](icloud-mail.md). It is a separate connection from iCloud
  Mail; connect help suggests a password named "Praxis Calendar".
- Both iCloud providers resolve the account and password through
  `resolve_personal_password` in `services/integrations/credentials/`. It
  raises the reconnect error when the connection needs a new password, and
  returns the `mark_credential_rejected` callback for a refused one.
- Enable it by adding `icloud_calendar` to `INTEGRATIONS_ENABLED_PROVIDERS`.
  It needs no settings or secrets of its own.

## CalDAV client

- `client.py` sends `PROPFIND` and `REPORT` only, through the shared HTTP seam
  with the `read` policy, Basic authentication, and responses bounded to
  8 MB. XML is parsed with `defusedxml`.
- Discovery starts at the fixed `https://caldav.icloud.com/`. Every URL the
  client requests, including redirects and the calendar home Apple names,
  must be HTTPS on `icloud.com` or a subdomain; anything else fails with
  `error_code="untrusted_host"` before a request is sent.
- Discovery follows `current-user-principal`, then `calendar-home-set`, which
  points at the account's partition host (`pNN-caldav.icloud.com`), then
  lists the home with `Depth: 1`. It keeps collections whose resource type is
  `calendar` and that support `VEVENT`, so Reminders lists, the scheduling
  inbox and outbox, and notifications are skipped. Each calendar becomes one
  `icloud_calendar` resource whose external ID is the collection path.
  Metadata records the collection URL, colour, declared time zone, whether
  the person can write to it, and `shared_with_me` for someone else's shared
  calendar. A calendar that disappears is removed by the next discovery.
- Praxis talks to iCloud only when a tool, a picker, or discovery runs.

## Tools

| Tool | CalDAV request | Notes |
| --- | --- | --- |
| `icloud_calendar_list_events` | `REPORT calendar-query` with `time-range`, per selected calendar | Window defaults to today and is at most 62 days. Optional text filter on title and location. Up to 100 events per calendar, by start. |
| `icloud_calendar_read_event` | `REPORT calendar-multiget` for one href | Description up to 20,000 characters, up to 100 attendees with responses, the repeat rule in words, and the event URL. |

- **Time zones.** Results use `time_zone`, which defaults to the calendar's
  declared zone, else the deployment's `TIMEZONE`, the zone the agent's
  current time uses. iCloud reports no zone for its calendars, so the
  deployment zone is the usual default. Timed events return ISO 8601 with that zone's
  offset and name their own IANA zone in `event_time_zone`. All-day events
  return dates only, with an exclusive end, and are never converted. An
  event with no zone (`is_floating`) is read in the result's zone. Windows
  zone names and custom `VTIMEZONE` blocks resolve through `icalendar`.
- **Recurrence.** `operations/recurrence.py` expands series locally with
  `icalendar` and `dateutil.rrule`: `RRULE`, `RDATE`, and `EXDATE`, with
  each moved occurrence (a `VEVENT` with `RECURRENCE-ID` and the same `UID`)
  replacing its slot. Slots match in UTC, because iCloud writes some
  `RECURRENCE-ID` values with `TZID` and others in UTC. The server query is
  padded by 14 hours each side so floating and all-day events aren't missed,
  then events are filtered against the exact window.
- **Hostile repeat rules.** Invitations from other people land in the
  calendar, so a rule is untrusted input. Parsing and expansion run off the
  event loop. A series stops after 50,000 starts generated from its first
  one, which keeps a daily series complete for about 130 years. An event
  whose rule repeats hourly or faster is left out of the list. A calendar
  that takes more than 20 seconds to expand returns
  `error_code="response_too_large"`.
- **References.** An `icloud_event` reference holds the calendar path, the
  event href, the `UID`, and the occurrence's UTC slot. Before any request,
  the calendar must be selected in active context and the href must name a
  file directly inside that calendar; both checks fail with the same "isn't
  in your selected iCloud calendars" message.
- **Private events.** On a calendar shared with the person, an event marked
  `CLASS:PRIVATE` or `CONFIDENTIAL` shows "Private appointment" with no
  location, description, organiser, or attendees. `sensitivity` is always
  returned.
- **Untrusted content.** Titles, locations, descriptions, URLs, and organiser
  and attendee names and addresses are untrusted nodes with
  `source_kind="icloud_event"` and the `UID` as the source reference.
- The web module renders both tools with the shared calendar kit in
  `components/tool-ui/calendar/`. Its parser turns offset times into
  wall-clock times in the result's zone and all-day dates into midnight, the
  form the kit formats.

## Failures

A 401 from Apple, which is what a revoked app-specific password gets, raises
`IntegrationAuthError` with `error_code="reconnect_required"` and moves the
connection to `needs_credential`, as in [iCloud Mail](icloud-mail.md#reconnecting).
A 403 or 404 on a selected calendar returns `error_code="calendar_missing"`
and asks the person to refresh the connection. In both cases the calendar's
entry in the result is an error, never an empty event list, so a scheduled
briefing says reconnection is needed instead of reporting a free day.
