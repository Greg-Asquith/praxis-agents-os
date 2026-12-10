<!-- docs/implementation/integrations/icloud-calendar.md -->

# iCloud Calendar

iCloud Calendar is a personal provider. Each person connects with their Apple
Account email and an app-specific password, chooses which calendars agents can
see, and agents list and read events. With approval each time, agents create,
change, and cancel events, and iCloud emails the attendees. Backend paths are
relative to `apps/api/`; frontend paths to `apps/web/`.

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

- `client.py` sends `PROPFIND` and `REPORT` through the shared HTTP seam with
  the `read` policy, Basic authentication, and responses bounded to 8 MB. XML
  is parsed with `defusedxml`. Approved writes send one conditional `PUT` or
  `DELETE` with the `mutation` policy, which never retries, so a lost reply is
  recorded as unverified.
- Discovery starts at the fixed `https://caldav.icloud.com/`. Every URL the
  client requests, including redirects and the calendar home Apple names,
  must be HTTPS on `icloud.com` or a subdomain; anything else fails with
  `error_code="untrusted_host"` before a request is sent.
- Discovery follows `current-user-principal`, then `calendar-home-set`, which
  points at the account's partition host (`pNN-caldav.icloud.com`), then
  lists the home with `Depth: 1`. It keeps collections whose resource type is
  `calendar` and that support `VEVENT`, so Reminders lists, the scheduling
  inbox and outbox, and notifications are skipped. Each calendar becomes one
  `icloud_calendar` resource whose external ID is the collection path. It is
  writable when Apple grants the account `write` on it. Metadata records the
  collection URL, colour, declared time zone, `read_only`, `shared_with_me`
  for someone else's shared calendar, `user_addresses`: the account's
  `mailto:` addresses from the principal's `calendar-user-address-set`, with
  Apple's preferred one first, and `user_identities`: every entry in that set
  plus the principal's own path, normalised. A calendar that disappears is removed by the
  next discovery.
- Praxis talks to iCloud only when a tool, a picker, or discovery runs.

## Tools

| Tool | CalDAV request | Notes |
| --- | --- | --- |
| `icloud_calendar_list_events` | `REPORT calendar-query` with `time-range`, per selected calendar | Window defaults to today and is at most 62 days. Optional text filter on title and location. Up to 100 events per calendar, by start. |
| `icloud_calendar_read_event` | `REPORT calendar-multiget` for one href | Description up to 20,000 characters, up to 100 attendees with responses and what iCloud did with each invitation (`invitation`: `sent`, `delivered`, `failed`, or `not_sent`, with iCloud's code as `invitation_code` when it is a plain status code, from the attendee's `SCHEDULE-STATUS`), the repeat rule in words, and the event URL. |
| `icloud_calendar_create_event` | `PUT` with `If-None-Match: *` | Approval required. One selected calendar the person can edit; up to 100 attendees. |
| `icloud_calendar_update_event` | `calendar-multiget`, then `PUT` with `If-Match` | Approval required. Subject, times, attendees, description, or location of one event or occurrence. |
| `icloud_calendar_cancel_event` | `calendar-multiget`, then `DELETE`, or `PUT` with `If-Match` for an occurrence | Approval required. Only meetings the account organises. |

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
- The web module renders the read tools with the shared calendar kit in
  `components/tool-ui/calendar/`. Its parser turns offset times into
  wall-clock times in the result's zone and all-day dates into midnight, the
  form the kit formats.

## Writes

Writes follow the [Outlook Calendar](microsoft-graph.md#outlook-calendar-writes) rules: every write
needs approval (`supports_auto=False`), and the times, attendees, calendar,
and time zone the approver saw are the ones sent. They differ where CalDAV
does.

- **Invitations.** iCloud schedules for the organiser (CalDAV scheduling,
  RFC 6638): saving an event with an `ORGANIZER` and `ATTENDEE`s makes iCloud
  email the invitations, updates, and cancellations. Praxis sends no email
  itself. A new invitee carries `CN` and `EMAIL` parameters, as Apple's own
  calendar apps write them: without them iCloud marked the invitation to an
  attendee outside Apple as failed (live check, 2026-12-10). A new event with attendees gets the first of `user_addresses` as its
  organiser; with no recorded address, the write stops with
  `error_code="no_organizer_address"` and asks for a refresh.
- **Target.** A create goes in the `calendar` argument, else the only
  selected calendar the person can edit; with more than one, the agent is
  asked to choose before approval. Updates and cancellations take an event
  reference and need its calendar selected and writable before any request.
- **No duplicates.** A create writes `{collection}/{uid}.ics`, where the UID
  is derived from the run and tool call, with `If-None-Match: *`. A rerun of
  the same approved call gets 412 for its own event and reports it applied.
- **No overwrites.** An update or cancellation reads the event with its ETag
  just before the write and sends `If-Match`. If the event changed in
  between, iCloud answers 412 and the result is `error_code="event_changed"`.
- **Occurrences.** Changing an occurrence of a repeating event adds or edits
  a moved copy (a `VEVENT` with `RECURRENCE-ID` in the series' own zone), so
  the rest of the series and its repeat rule stay as they were. Cancelling an
  occurrence adds an `EXDATE` and drops any moved copy. A reference to a
  repeating event without an occurrence is refused before any write
  (`error_code="occurrence_required"`), so a whole series is never changed or
  deleted. Repeat rules are never edited.
- **Organiser.** iCloud rewrites the organiser of a saved event, even one
  with no attendees, to the account's principal path (such as
  `/aMTg.../principal/`), so the account is recognised by any of its
  identities, not only its email addresses. An event whose `ORGANIZER` is
  none of them is someone else's meeting; update and cancel refuse it with
  `error_code="not_organizer"` before anything is recorded or sent.
- **Delivery.** iCloud records the result on each attendee as
  `SCHEDULE-STATUS` (`1.2` means delivered). An address that belongs to an
  Apple Account gets the invitation in that account's Apple Calendar, not by
  email, so it won't appear in that address's mailbox or Google Calendar.
- **Inviting yourself.** An attendee that is one of the account's own
  addresses is asked again before approval: the account organises the event,
  so iCloud wouldn't invite it.
- **All-day events.** A create with `is_all_day` writes dates with an
  exclusive end. An update keeps an all-day event all day and writes the
  dates of the new start and end.
- **Updates.** Each write bumps `SEQUENCE` and stamps `DTSTAMP` and
  `LAST-MODIFIED`. Replacing attendees keeps each remaining person's response
  and the account's own entry; an empty list removes the organiser too, so
  the event stops being a meeting.
- **Time zones.** Times are local to `time_zone`, else the calendar's zone,
  else `TIMEZONE`, and are written with that `TZID` and a matching
  `VTIMEZONE` that `icalendar` builds.
- **Evidence.** Pending audit details hold counts, times, the zone, and the
  UID, never subjects, descriptions, or addresses. The web module's create,
  update, and cancel cards use the shared calendar options line with All Day
  only, and the cancel card says when an event with no attendees was deleted.

## Failures

A 401 from Apple, which is what a revoked app-specific password gets, raises
`IntegrationAuthError` with `error_code="reconnect_required"` and moves the
connection to `needs_credential`, as in [iCloud Mail](icloud-mail.md#reconnecting).
A 403 or 404 on a selected calendar returns `error_code="calendar_missing"`
and asks the person to refresh the connection. On a write, a 403 is
`calendar_read_only`, a 404 is `event_missing` (a cancellation treats it as
done), and a 412 is `event_changed`. In both cases the calendar's
entry in the result is an error, never an empty event list, so a scheduled
briefing says reconnection is needed instead of reporting a free day.
