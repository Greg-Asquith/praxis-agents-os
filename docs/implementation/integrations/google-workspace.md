<!-- docs/implementation/integrations/google-workspace.md -->

# Google Workspace

No Google Workspace provider is built yet. Drive, Calendar, Sheets, Docs,
and Slides are planned as one provider package each, calling Google's hosted MCP
servers (plans 318 to 322). This page holds the live qualification record
that those plans depend on. Plan 318 slice B adds the setup guide and
connection health reasons here. The shared MCP client already shows Google's
confirmation forms in the tool row and answers them on resume
([agent runtime](../../architecture/agent-runtime.md#vendor-confirmations)).

## Google Cloud project

Each product needs two services enabled in the project that owns the OAuth
client: the product API and its MCP service. The GCP bootstrap enables both
for Drive, Sheets, Docs, Slides, and Calendar (`deploy/gcp/README.md`,
step 2). To enable them by hand, run:

```bash
gcloud services enable \
  drive.googleapis.com drivemcp.googleapis.com \
  sheets.googleapis.com sheetsmcp.googleapis.com \
  docs.googleapis.com docsmcp.googleapis.com \
  slides.googleapis.com slidesmcp.googleapis.com \
  calendar-json.googleapis.com calendarmcp.googleapis.com \
  --project=PROJECT_ID
```

Replace `PROJECT_ID` with the project that owns the OAuth client.

A newly enabled MCP service can take about a minute to reach every Google
front end. During that time some calls succeed and others still return the
"has not been used in project" error.

A deployment uses three Google OAuth clients: the Gmail client
(`GMAIL_OAUTH_*`), one for Calendar (`GOOGLE_CALENDAR_OAUTH_*`), and one
shared by Drive, Sheets, Docs, and Slides (`GOOGLE_DRIVE_OAUTH_*`). Each
Workspace client is a **Web application** client with **Use this client
for an AI-powered agent** selected, created in the Cloud Console under
**Google Auth Platform > Clients > Create Client**. The setting sits on
the same page as the redirect URIs. The Praxis integration callback
(`INTEGRATIONS_OAUTH_REDIRECT_URI`) works as the redirect URI.

## Live qualification record

Plan 318 step 0. Run on 2026-12-13 against a Google Workspace account in
the operator's own tenant, with the probe sending the same authorisation
parameters as the Praxis OAuth engine (`access_type=offline`,
`prompt=consent`, `include_granted_scopes=false`, PKCE S256). The probe
calls only the MCP servers, Google's token endpoint, and OpenID userinfo,
never a Workspace REST API (plan 318 decision 9).

### 1. Status and terms

Google's setup guide covers Gmail, Drive, Docs, Sheets, Slides, Calendar,
Chat, Tasks, and People as generally available. Only Classroom and
Universal Search (`workspacemcp`) remain in the Developer Preview Program.
Calendar's setup page no longer carries a Developer Preview banner. Setup
asks you to accept the Google API Services User Data Policy; no separate
MCP terms apply. No server that plans 319 to 322 need is preview-only.

### 2. Project setup

See [Google Cloud project](#google-cloud-project).

### 3. Token flow

- An agent client grants `openid`, `email`, and `drive.readonly` through the
  redirect flow, returns a refresh token, and refreshes. OpenID userinfo
  works with the agent client, so the engine's `google_userinfo` identity
  step needs no change. The agent setting and the Praxis redirect flow
  work together.
- **MCP service not enabled.** `tools/call` returns HTTP 403 with no
  `WWW-Authenticate` header. The body is a JSON-RPC `result`, not an
  `error`, with `isError: true` and one text part: "Drive MCP API has not
  been used in project PROJECT_NUMBER before or it is disabled. Enable it
  by visiting
  `https://console.developers.google.com/apis/api/drivemcp.googleapis.com/overview?project=PROJECT_NUMBER`
  then retry." The text and service name are the only signal.
  `initialize` and `tools/list` still succeed.
- Client without the agent setting: not run, by operator decision. Google
  documents a generic `invalid token` error.

### 4. Scopes per tool

- **Missing scope.** `tools/call` returns HTTP 403 with
  `WWW-Authenticate: Bearer realm="https://accounts.google.com/",
  error="insufficient_scope", scope="..."`, listing every scope that would
  work. The body is a `result` with `isError: true` and the text "Request
  had insufficient authentication scopes." Recorded on Drive `create_file`
  with only `drive.readonly`; it lists `drive`, `drive.appdata`,
  `drive.appfolder`, `drive.file`, and `drive.resource`.
- A missing-scope header lists every accepted scope, so the probe read the
  accepted set from a token that lacked it:

  | Tool | Works with | Accepted scopes |
  | --- | --- | --- |
  | Drive `search_files`, `list_recent_files`, `get_file_metadata`, `read_file_content`, `download_file_content` | `drive.readonly` | |
  | Sheets `get_spreadsheet`, `get_values` | `drive.readonly` alone | |
  | Slides `read_presentation` | `drive.readonly` alone | |
  | Calendar `list_calendars` | `calendar.calendarlist.readonly` | `calendar.calendarlist`, `calendar.readonly`, `calendar` |
  | Calendar `list_events`, `search_events` | `calendar.events.readonly` | `calendar.events`, `calendar.readonly`, `calendar` |
  | Calendar `suggest_time` | `calendar.events.freebusy` | `calendar.freebusy`, `calendar.events`, `calendar.readonly`, `calendar` |
  | Drive `create_file`, `copy_file`, `trash_file` | `drive.file` | for `create_file`, the five listed above |
  | Sheets `update_values` | `spreadsheets` | |
  | Docs `update_doc` | `documents` | |

  Sheets, Docs, and Slides reads need no product scope when `drive.readonly`
  is granted, so the read-only providers can ask for `drive.readonly` alone.
  Docs `read_doc` wasn't run on its own: the account held no Google Doc
  before the probe created one.
- **Restricted events fail the whole list.** Calendar `list_events` returns
  HTTP 200 with `isError: true` and "Cannot complete request because one or
  more events are restricted by DLP or grounding policies." whenever the
  range contains one restricted event. The other events in the range aren't
  returned. Days without the restricted event list normally.

### 5. Authenticated snapshot

- Drive: authenticated `tools/list` on `/mcp/v1` (18 tools) and
  `/mcp/v1self` (12 tools) is identical to the unauthenticated list,
  hash for hash. `initialize` now returns one-line boilerplate
  `instructions` ("This is an MCP server provided by Drive API...").
- Calendar (9 and 8 tools), Sheets (9 and 9), Docs (2 and 2), and Slides (4
  and 4): identical to the unauthenticated lists, hash for hash. Every server
  now sends one-line boilerplate `instructions`.

### 6. Confirmations

Google's servers speak the stateless MCP protocol, version `2026-07-28`, for
confirmations. A held-open stream with `elicitation/create` isn't used.

- **Capabilities travel on every call.** `initialize` capabilities are
  ignored. Each `tools/call` carries `params._meta` with
  `io.modelcontextprotocol/protocolVersion` (`2026-07-28`),
  `io.modelcontextprotocol/clientInfo`, and
  `io.modelcontextprotocol/clientCapabilities`
  (`{"elicitation": {"form": {}}}`). Without it, a call Google wants
  confirmed returns JSON-RPC error `-32021` ("This action requires user
  confirmation, which this client does not support.") with
  `data.requiredCapabilities.elicitation.form`.
- **Headers.** With `MCP-Protocol-Version: 2026-07-28`, every request also
  needs `Mcp-Method` (the JSON-RPC method) and, on `tools/call`, `Mcp-Name`
  (the tool name). Without them Google returns HTTP 400 with JSON-RPC error
  `-32020` "Header mismatch".
- **A confirmation is a result, not a wait.** Google returns HTTP 200 with
  `result.resultType: "input_required"`, an `inputRequests.approval_choice`
  entry holding an `elicitation/create` request in `form` mode, and an
  opaque `requestState` (176 characters for `trash_file`). Google runs
  nothing yet. To answer, the client repeats the same `tools/call` with
  `params.requestState` and
  `params.inputResponses.approval_choice` (`{"action": "accept",
  "content": {"approval_choice": "ALLOW_ONCE"}}`). Google documents that a
  pending confirmation expires after 7 days. No URL-mode request was seen.
- **The form.** For Drive `trash_file`, the message is Markdown ("You're
  about to move **"praxis-qual-copy"** to the trash."), and the schema is
  one required string, `approval_choice`, with `ALLOW_ONCE` ("Allow once")
  and `DENY_ONCE` ("Don't allow"). Its title is "Allow praxis-probe to use
  trash_file?", built from `clientInfo.name`. Google's guide says trashing
  never offers a saved approval. Other tools may offer
  `ALLOW_TOOL_ALWAYS`, `ALLOW_RESOURCE_ALWAYS`, `ALLOW_AUDIENCE_ALWAYS`, or
  `ALLOW_OWNER_ALWAYS`, and Google says any call may need confirmation.
- **Answers.** `accept` with `ALLOW_ONCE` runs the tool and returns
  `resultType: "complete"` with the tool's normal result. An answer 337
  seconds after the form still worked. `accept` with `DENY_ONCE`,
  `decline`, and `cancel` all return HTTP 200, `resultType: "complete"`,
  `isError: true`, and "Action canceled. The user declined the
  confirmation request." No `_meta["google.com/error"]` reason came back,
  so the text is the only way to tell a refusal from a tool failure.
- **Binding.** A tampered `requestState` returns a fresh form and runs
  nothing. Sending a used `ALLOW_ONCE` answer again returns "Precondition
  check failed."; the file was already in the trash, so this doesn't show
  whether Google refuses reused state on its own. An `ALLOW_ONCE` answer
  sent with a valid `requestState` but a different `fileId` (another test
  file) ran nothing: Google returned a fresh form naming the new file, and
  neither file was trashed. An answer counts only for the arguments its
  form showed.
- **Which writes Google confirmed** (default admin policy, Workspace
  account):

  | Tool | Confirmed | Choices offered |
  | --- | --- | --- |
  | Drive `create_file`, `copy_file` | No | |
  | Sheets `update_values` | No | |
  | Docs `update_doc` | No | |
  | Drive `trash_file` | Yes, every call | Allow once, Don't allow |
  | Calendar `create_event`, no guests | Yes | Allow once, Always allow this tool, Don't allow |
  | Calendar `create_event`, an external guest | Yes | Allow once, Always allow for this recipient, Always allow this tool, Don't allow |
  | Calendar `update_event` | Yes | Allow once, Always allow for this event, Always allow this tool, Don't allow |
  | Calendar `delete_event` | Yes, every call | Allow once, Don't allow |

  The Calendar forms show the event in Markdown: title, time, guests
  (marked "(external)", with "Calendar not visible"), description,
  conferencing, and for updates each changed field with its old value. The
  solo create also says whether the time clashes with the calendar. Google
  added a Meet link to the event with a guest, though the call didn't ask
  for one, and none to the solo event.
- Saved approvals ("Always allow ...") were offered but not chosen, so how
  long they last and how to clear them is unverified.
- Drive `create_file` converts to a Google type by default: `mimeType` is
  the target type, so `text/plain` makes a Google Doc.

### 7. Consumer accounts

Not run, by operator decision (2026-12-13): the qualification uses only the
Workspace account. Whether the servers work for `@gmail.com` accounts is
unverified.

### 8. Admin controls

Not run, by operator decision (2026-12-13). The errors for a client that a
Workspace admin blocks are unrecorded, so the failure classifier has no
`admin_blocked` code until one is seen.

### 9. Limits

Each MCP service has its own quota, separate from the product API's. The
Cloud Console (**APIs & Services > Quotas**) shows these defaults for the
project, read on 2026-12-14:

| Service | Per day, per project | Per minute, per user | Per minute, per project |
| --- | --- | --- | --- |
| `drivemcp` | 5,000 | point and list reads 3,000 each, writes 1,000, downloads 1,000 | point and list reads 10,000 each, writes 4,000, downloads 4,000 |
| `calendarmcp` | 5,000 | 600 | 10,000 |
| `sheetsmcp` | 5,000 | reads 60, expensive reads 30, writes 60 | reads 3,000, expensive reads 150, writes 600 |
| `docsmcp` | 5,000 | reads 300, expensive reads 30, writes 60 | reads 3,000, expensive reads 150, writes 600 |
| `slidesmcp` | 5,000 | reads 60, expensive reads 30, writes 60 | reads 3,000, expensive reads 150, writes 600 |

- **The daily cap is the strict one.** The 5,000 requests a day are per
  project, shared by every person in the deployment, and reset at midnight
  Pacific Time. Google's quota pages say failed calls, including results
  with `isError: true`, count toward it, and that `/mcp/v1` and
  `/mcp/v1self` share it. Calendar's page says `delete_event` costs 10
  units.
- **Raising it.** The daily cap belongs to Google's Standard Tier. Going
  past it needs the Scaled Tier, which needs a billing account, plus a
  quota increase request. Google says Drive and Calendar MCP calls on the
  Scaled Tier are billed from 1 April 2027, and Sheets and Slides calls
  aren't billed yet. Each deployment's own project carries this, so one
  customer's use never draws on another's.
- **Errors.** Google documents HTTP 429 for per-minute limits. The probe
  didn't reach a limit, so the exact body and whether `Retry-After` is
  sent are unverified. A public report shows the daily cap as a 429 with
  "Quota exceeded for quota metric 'Daily Free Requests'".
- Retries of `isError` results spend quota and change nothing, so
  wrappers must not retry them.

Sources: Google's quota pages for
[Drive](https://developers.google.com/workspace/drive/api/guides/quotas),
[Calendar](https://developers.google.com/workspace/calendar/api/guides/quotas),
[Sheets](https://developers.google.com/workspace/sheets/api/limits),
[Docs](https://developers.google.com/workspace/docs/api/limits), and
[Slides](https://developers.google.com/workspace/slides/api/limits), and
[quota usage tiers](https://developers.google.com/workspace/guides/quota-usage-tiers).

### 10. Large content

No size limit was reached. Slides `read_presentation` returned 1.9 MB of
JSON for an ordinary deck, and Drive `download_file_content` returned 1.8 MB
for the same deck exported as a PDF. Drive `read_file_content` returned
41 KB for a spreadsheet. Wrappers must cap what they pass to the model.
