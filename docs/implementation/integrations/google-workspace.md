<!-- docs/implementation/integrations/google-workspace.md -->

# Google Workspace

Google Drive is built as a provider on Google's hosted Drive MCP server that
reads files and creates new ones. It is the one integration for Google's file
products: its Google Sheets tools read spreadsheets through Google's Sheets
MCP server on the same connection, and Docs and Slides tools will join it the
same way (pending). Calendar is planned as its own provider and is pending.
This page covers the Google Cloud setup, the shared Google layer, the Drive
provider and its Sheets tools, connection health reasons, and the live
qualification record they depend on. The shared MCP
client shows Google's confirmation forms in the tool row and answers them on
resume ([agent runtime](../../architecture/agent-runtime.md#vendor-confirmations)).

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

## Set up a Google Workspace product

To let people connect Google Drive, complete these steps once per deployment:

1. In the Google Cloud project that owns the OAuth client, enable the product
   API and its MCP service, as the previous section shows.
2. In the Cloud Console, go to **Google Auth Platform > Clients > Create
   Client** and create a **Web application** client. Select **Use this client
   for an AI-powered agent**, and add `INTEGRATIONS_OAUTH_REDIRECT_URI` as an
   authorised redirect URI.
3. Under **Google Auth Platform > Data Access**, add the scopes Drive asks for:
   `openid`, `email`, `drive.readonly`, `drive.file`, `documents`,
   `spreadsheets`, and `presentations`.
4. Set `GOOGLE_DRIVE_OAUTH_CLIENT_ID` and `GOOGLE_DRIVE_OAUTH_CLIENT_SECRET`
   to that client's values. On GCP, bind both through
   `RUNTIME_SECRET_BINDINGS` (`deploy/gcp/.env.example`).
5. Add `google_drive` to `INTEGRATIONS_ENABLED_PROVIDERS` and restart the API
   and worker.

Enable both the Drive and Sheets MCP services (step 1): the Sheets tools run
on the Drive connection, and fail with `mcp_service_disabled` until
`sheetsmcp.googleapis.com` is on. Each person then connects their own Drive
from the integrations page. `documents`, `spreadsheets`, and `presentations`
allow edits to any Doc, Sheet, or deck the person can edit. No tool uses them
yet. A connection keeps the scopes it was made with until the person chooses
**Reconnect** from its menu, so one made before Drive asked for `drive.file`
stays read-only. The connection keeps working, and keeps
its chosen account, while they sign in.

Each MCP service allows 5,000 requests a day per project on Google's Standard
Tier, shared by everyone in the deployment, and failed calls count too
([Limits](#9-limits)). Every Drive tool call makes one request. These make
two: `google_drive_get_file`, an image read, a save to Files, a create or copy
whose reply is lost, and a write the person confirms. Each server's tool list
is read at most once an hour per process. To go past the cap, move the project
to the Scaled Tier, which needs a billing account, and request a quota
increase.

## Shared Google layer

`services/integrations/google_workspace_mcp/` is the layer every Google
Workspace provider uses on top of the vendor MCP client
([integration packaging](../../architecture/integration-packaging.md)):

- `google_mcp_client` targets `/mcp/v1` in the stateless `2026-07-28` mode
  and sends `Praxis` as the client name, so Google's forms read "Allow Praxis
  to use ...".
- `call_google_tool` calls one pinned tool once. An `isError` result is
  classified and raised, never retried, because failed calls spend quota.
- Google edits its tools without notice. A new optional input, reply field, or
  description is logged and the call runs. A call Google's tool no longer
  takes is refused with `provider_changed_tool` before it is sent.
- The classifier reads the HTTP status, `WWW-Authenticate`, and reply text,
  because Google sends most failures as a `403` or `200` result with
  `isError: true` rather than a JSON-RPC error.
- `check_google_connection` runs `server/discover` and the product's cheapest
  read. Each process keeps a healthy answer for an hour per connection and a
  recovery code for five minutes, so a finished fix shows on the next try.
  Discovery records a recovery code as the connection's degraded reason; any other failure, such
  as a refused token refresh, fails discovery as before.

## Connection health reasons

A tool result carries the code as `error_code` and the fix as its message.
Discovery records the same code as the connection's status reason:

| Code | What happened | Fix |
| --- | --- | --- |
| `mcp_service_disabled` | The product's MCP service isn't enabled in the OAuth client's project. | An administrator enables the service the message names (for Drive, `drivemcp.googleapis.com`), then tries again. |
| `scope_missing` | The grant lacks a scope the tool needs. | The person reconnects and allows everything the product asks for. |
| `agent_client_required` | Google refused the token again after a refresh, which is how it answers a client without the AI agent setting. | An administrator selects **Use this client for an AI-powered agent** on the client and saves, then the person reconnects. |
| `quota_daily` | The project used the day's 5,000 requests. Not retried. | Wait until midnight Pacific Time, or move to the Scaled Tier. |
| `quota_minute` | A per-minute limit, after the shared retries backed off. | Wait a minute, then try again. |
| `restricted_by_policy` | A data loss prevention or grounding policy withheld the content. | Ask a Workspace administrator about the policy. |

Discovery uses the token it checked moments earlier, so a `401` that
survives the client's retry reads as `agent_client_required` there. Its fix
ends with reconnecting, which also clears a revoked grant. A Workspace admin
block has no code yet, because the live qualification recorded no
admin-block reply.

## Google Drive

`integrations/google_drive/` discovers one `google_drive_account` resource
per grant, named by the account's email address, and runs the health check.
The provider pins eight of the server's tools and wraps them as five read
tools, one save into Files, and two writes. All default to `auto` and stay
out of Code Mode. Only the writes take Google's confirmations:

| Praxis tool | Google MCP tools | Returns |
| --- | --- | --- |
| `google_drive_search_files` | `search_files` | Up to 25 files whose title or text contains the words, optionally of one kind, outside the bin |
| `google_drive_list_folder` | `search_files` | Up to 50 files and folders directly inside a folder, or the top of My Drive when no folder is given, newest first |
| `google_drive_list_recent_files` | `list_recent_files` | Up to 25 files the person worked on recently |
| `google_drive_get_file` | `get_file_metadata`, `get_file_permissions` | Details, link sharing, and up to 100 people or groups with their roles |
| `google_drive_read_file` | `read_file_content`, and `download_file_content` for images | Up to 64 KiB of Google's text, and optionally up to 50 comment threads. For a PNG or JPEG, the image itself too, up to 5 MiB |
| `google_drive_save_to_files` | `get_file_metadata`, `download_file_content` | A new workspace File of up to 20 MiB, with the Drive file it came from |
| `google_drive_create_file` | `create_file`, and `search_files` when the reply is lost | A new Google Doc, Sheet, Slides deck, folder, or uploaded file, with its link |
| `google_drive_copy_file` | `copy_file`, and `search_files` when the reply is lost | The copy, with its link |

The wrappers fix Google's optional arguments in code: snippets are always
left out, and search asks for rich metadata so owner names arrive. Search
turns the words into one quoted `fullText contains` clause plus a MIME type
filter, so model text never becomes query syntax. Folder listing sends
`parentId = 'ID' and trashed = false`, where the ID is `root` or a folder
reference's ID, which allows only letters, digits, `-`, and `_`.

Every name, owner, description, comment, display name, MIME type, and file
text is an untrusted-content node with `google_drive_file` provenance. Email
addresses appear only for the person's own address and for addresses in their
organisation's domain, and never for `gmail.com` or `googlemail.com` accounts.
View links are kept only for HTTPS `drive.google.com` and `docs.google.com`
URLs.

For a PNG or JPEG, `google_drive_read_file` returns Google's text, which is
Google's own reading of the image, and attaches the image when the agent's
model can see images. `download_file_content` replies with `structuredContent`
`{id, title, mimeType, content}`, where `content` is base64, and repeats it as
a text part (recorded 2026-12-14). A 1.9 MB screenshot is about a 5 MB reply,
so the Drive client accepts replies up to 16 MiB. An image over 5 MiB, or a
reply over the cap, returns the text with no `image`. The model gets the
image, and `save_tool_result` keeps the same bytes as a hidden File on the
conversation, so the tool row shows the picture above Google's text. When the
workspace can't keep the image, for example because its storage is full, the
read returns the text alone.

`google_drive_read_file` refuses a file type Google can't read as text before
any request, using the MIME type the file reference carries. Text is cut at
64 KiB without splitting a character, at the last line break within 8 KiB of
the cap, so table rows stay whole. Google's reply has no completeness flag, so
the tool description says Google may leave out part of a very large file.

`google_drive_save_to_files` is an internal write on the read-only grant, the
same model as SharePoint copies: the Drive file is unchanged, and an operator
can switch the tool to `approval`, with the folder editable on the card. It
reads the file's details first, so the type and size come from Google, not
the reference. Google Docs export as DOCX, Sheets as XLSX, and Slides as
PPTX; any other type Files accepts keeps its own type, and folders, forms,
shortcuts, and SVG files are refused. An uploaded file over 20 MiB fails
before the download. Google's own types report no size, so their export is
bounded by the reply: the save's Drive client accepts about 54 MiB, because
Google sends the base64 twice, and the decoded bytes are checked again
before a File is created. The 20 MiB limit keeps a save inside the API's
memory headroom. An Office export that isn't a ZIP container fails, so
Google's plain-text fallback is never saved under an Office type. The File
goes through `services/integrations/files/create_copy.py` with the agent as
revision actor, linked to the conversation, and the audit event records the
source account and file ID.

`google_drive_create_file` and `google_drive_copy_file` need `drive.file`.
Discovery marks the account writable only when the grant has it, and both
tools refuse a read-only account before any request, asking the person to
reconnect. The account is the folder's or the copied file's, or the only
selected account. Create takes a title, a kind (`document`, `spreadsheet`,
`presentation`, `folder`, or `upload`), an optional folder, and either text or
a workspace File. It sends `title`, `parentId`, and `contentMimeType`, plus
`textContent` or `base64Content`, and never the deprecated `content` or
`mimeType` fields. A document's text goes as `text/plain` and a spreadsheet's
as `text/csv`, which Google converts to a Doc and a Sheet. With no text,
`contentMimeType` is the Google type itself. An upload sends a workspace File
of up to 20 MiB with its own type, and Google converts Word, Excel, and
PowerPoint files to its own types. Copy sends the file ID and an optional
title and folder; a folder can't be copied.

Google's confirmations show in the tool row
([agent runtime](../../architecture/agent-runtime.md#vendor-confirmations)),
and the person's answer and choice go in the write's audit intent. Google
asks before creating in a shared folder. For an upload the saved form keeps
a SHA-256 digest, not the bytes; on the answer, the tool reads the File
revision pinned when Google asked and sends it only if it matches the digest.
When Google asks the person to confirm, it has run nothing, so the audit
record closes that attempt as skipped with the reason
`vendor_confirmation_required`. The answer starts a new attempt with its own
record.

Neither write is retried. When Google's reply is lost, the write is recorded
as unverified, and one `search_files` call lists up to five files the person
created since the call started with the same title, and the same folder when
it is known (My Drive for a create without one). The result shows them as
possible matches to check before trying again. A copy with no title and no
folder has nothing to search by, so it lists none.

Under approval, the card shows the title, folder, and text as editable fields,
and an upload's File revision is pinned, so a File that changed after review
fails.

The web module (`apps/web/src/integrations/google_drive/`) shows search,
folder, and recent files in the shared `FileTable` kit. Each Drive file
carries a stable `kind` (`folder`, `document`, `spreadsheet`, `presentation`,
`pdf`, `image`, or `file`), which `FileTable` turns into an icon beside the
name; each row opens in Drive from one icon link, and the type label stays a
hidden column for the CSV. A read shows an image file's picture first, with
Google's text behind a closed **Text Google Read From the Image** disclosure;
other files show their text in the shared `FileTextView`. Comments sit behind
a closed **Comments** disclosure. A save shows the Drive file with its link,
then the saved File with **Open in Files**. A create or copy shows the new
file with its type icon, folder, and an **Open in Google Drive** button, then
the source for a copy and the person's answer when Google asked first; an
unverified one shows the possible matches in a **Possible Matches** table.
When Google asks to confirm, the card shows the request as one row (type,
title, what it starts with, and folder) with Google's message in an alert
below it. Details show one line of facts, link
sharing as a badge, and a sharing table. Each person connects their own Drive;
the connect help says agents can read files, save copies in Files, and create
files and copies in Drive, but can't change, share, or delete files the person
already has.

## Google Sheets tools

`integrations/google_drive/sheets/` adds two `auto` reads to the Drive
provider. They use the Drive connection, account, and token, and call
Google's Sheets MCP server (`sheetsmcp.googleapis.com`), which accepts
`drive.readonly` for every read. Connection health stays Drive's.

| Praxis tool | Google MCP tool | Returns |
| --- | --- | --- |
| `google_drive_get_spreadsheet` | `get_spreadsheet` | Title, locale, time zone, up to 200 sheets with their sizes, hidden and frozen rows, and up to 100 named ranges in A1 notation |
| `google_drive_read_spreadsheet_range` | `get_values` | Up to 5,000 cells of one range as Google shows them, as rows keyed by column letter with their sheet row number |

Both take a spreadsheet link or ID and an optional account, which is needed
only when several are selected. A link must be HTTPS on `docs.google.com`
with a `/spreadsheets/d/ID` path; any other host fails before a request. A
link's `gid` marks the sheet it pointed at as `linked` in
`google_drive_get_spreadsheet`. That call sends a field mask, so a large
spreadsheet's reply holds only properties.

`google_drive_read_spreadsheet_range` parses A1 ranges, including
column-only, row-only, and quoted sheet names. A bounded range larger than
5,000 cells is cut to whole rows before the request, so Google never sends
the rest. Any other range, such as a sheet name, a named range, or R1C1
notation, is cut after the reply at the last whole row within the cap. A cut
result says `truncated` and names the range it covers and `next_range`, the
range to read next. Empty cells are left out of each row. The Sheets client
accepts replies up to 8 MiB, and a larger one asks the agent for a smaller
range. Once a result passes `AGENT_STRUCTURED_RESULT_MAX_CHARS`, the agent
gets a preview of 50 rows and the whole range is saved as a File
([tool dispatch](../tool-dispatch.md#retained-results-and-artifacts)). Like
every vendor MCP tool, both stay out of Code Mode.

Agents find a spreadsheet with `google_drive_search_files`, since Sheets has
no search. Drive's text of a Google Sheet can leave out rows, so
`google_drive_read_file` refuses a native Google Sheet and names the two
Sheets tools and the file ID to pass. An uploaded Excel file still reads
through Drive.

Spreadsheet titles, sheet names, named ranges, range strings, and cell text are
untrusted-content nodes with `google_sheets_spreadsheet` provenance. Numbers
and cell text without letters, such as `£1,204.50` or `14/12/2026`, stay
plain, since text with no letters can't carry an instruction. The range
string is always framed, because it holds the sheet name.

The Drive web module shows a spreadsheet's sheets and named ranges in tables
under the title and an **Open in Google Sheets** link (the sheet a link
pointed at carries a **From the link** badge, and named ranges show their
cells in monospace), and a range as a table with a **Row** column and one
column per letter. A cut range says where the rest starts. Both rows show the
Google Sheets mark, which the module supplies through `toolIcons`.

## Live qualification record

Run on 2026-12-13 against a Google Workspace account in
the operator's own tenant, with the probe sending the same authorisation
parameters as the Praxis OAuth engine (`access_type=offline`,
`prompt=consent`, `include_granted_scopes=false`, PKCE S256). The probe
calls only the MCP servers, Google's token endpoint, and OpenID userinfo,
never a Workspace REST API.

### 1. Status and terms

Google's setup guide covers Gmail, Drive, Docs, Sheets, Slides, Calendar,
Chat, Tasks, and People as generally available. Only Classroom and
Universal Search (`workspacemcp`) remain in the Developer Preview Program.
Calendar's setup page no longer carries a Developer Preview banner. Setup
asks you to accept the Google API Services User Data Policy; no separate
MCP terms apply. No server the planned providers need is preview-only.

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
  the target type, so `text/plain` makes a Google Doc. The probe sent the
  deprecated `mimeType`, so these Praxis calls are unverified live: an empty
  Doc, Sheet, Slides deck, or folder from `contentMimeType` alone; a Doc from
  `text/plain` and a Sheet from `text/csv` text; and a create in, or a copy
  of, a folder or file the person found through `drive.readonly`.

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
