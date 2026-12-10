<!-- docs/implementation/integrations/icloud-mail.md -->

# iCloud Mail

iCloud Mail is a personal, read-only provider. Each person connects their own
mailbox with their iCloud Mail address and an app-specific password, and
agents can list folders, search, and read messages without marking them as
read. Backend paths are relative to `apps/api/`; frontend paths to
`apps/web/`. Plan: [369](../../plans/apple/369-icloud-mail.md).

## Connection

- `integrations/icloud_mail/` declares `owner_scope="user"`,
  `auth_modes=("api_key",)`, and `required_form_fields=("account",
  "app_password")`, so it uses the personal pasted-secret flow in the
  [integration guide](README.md#connection-credentials). The account is the
  iCloud Mail address, not the Apple Account email: Apple refuses IMAP login
  for an Apple Account with no iCloud Mail, with the same response as a wrong
  password.
- Discovery logs in and creates one `icloud_mailbox` resource whose external
  ID is the address. It records the username form that worked
  (`login_form`: `name`, the part before `@`, or `address`) in the resource's
  `permissions_metadata`. Apple asks for the name part first, so the client
  tries that and falls back to the full address.
- Enable it by adding `icloud_mail` to `INTEGRATIONS_ENABLED_PROVIDERS`. It
  needs no settings or secrets of its own.

## IMAP client

- `client.py` opens `imap.mail.me.com:993` with TLS and certificate
  verification, a 30-second timeout, and debug output off. The host and port
  are constants; neither a person nor an agent can choose them.
- Each call opens one session in a worker thread (`asyncio.to_thread`), runs
  its work, and logs out. A per-account limit allows three sessions at once in
  each process. Praxis talks to iCloud only when a tool, a picker, a preview,
  or discovery runs: no polling, IDLE, or sync.
- `ImapSession` is the only command surface. It opens folders with `EXAMINE`,
  never `SELECT`, and refuses any `FETCH` that would set `\Seen` (`BODY[...]`
  or `RFC822` without `.SIZE`). It has no `STORE`, `COPY`, `MOVE`, or
  `EXPUNGE`, so reading can't change a message.
- Folder names travel in modified UTF-7 (`folders.py`). iCloud flags only
  Sent and Trash, so Inbox, Drafts, Archive, and Junk map by Apple's names.

## Tools

| Tool | IMAP commands | Notes |
| --- | --- | --- |
| `icloud_mail_list_folders` | `LIST "" "*"`, `STATUS (MESSAGES UNSEEN)` | Up to 200 selectable folders with their use. |
| `icloud_mail_search_messages` | `EXAMINE`, `UID SEARCH`, `UID FETCH` of headers with `BODY.PEEK` | Filters for sender, recipient, subject, text, dates, and unread. Newest arrival first, up to 25, no bodies. |
| `icloud_mail_read_message` | `EXAMINE`, `UID FETCH (BODY.PEEK[]<0.5000000>)` | Headers, text body up to 50,000 characters, and attachment names, types, and sizes. |

- Search sorts by UID, which rises with arrival, so `next_before_uid` is a
  stable cursor; pass it back as `before_uid`. iCloud matches text filters as
  case-insensitive substrings and finds nothing for a one-letter term, so
  terms need two characters. A term with non-ASCII characters travels as an
  IMAP literal, and only one such term fits in a search.
- A message reference (`icloud_mail_message`) holds the address, folder,
  `UIDVALIDITY`, and UID. When the folder's `UIDVALIDITY` has changed, or the
  message is gone, reads fail with `error_code="message_moved"` and the agent
  searches again. A reference in a tool result carries a fixed label, so the
  subject and sender reach the model only as untrusted content.
- Subjects, names, addresses, bodies, and attachment names are untrusted
  content with `source_kind="icloud_mail_message"`. Reads go through the
  shared audit runner, like Gmail reads.
- The web module shows message rows, the read view with its attachment list,
  and a folder table. Opening a message loads the HTML through the provider
  preview route, sanitised and framed like Gmail. The preview ref is
  `{uidvalidity}-{uid}-{base64url folder}`, which the web builds from the
  reference.

## Reconnecting

Apple revokes every app-specific password when the person changes their Apple
Account password, and it answers a revoked password with
`[AUTHENTICATIONFAILED]`. When a login is refused, the client tries the other
username form, then raises `IntegrationAuthError` with
`error_code="reconnect_required"` and a message asking to replace the
app-specific password. During a tool call, a picker, or a preview,
`mark_credential_rejected` moves the connection to `needs_credential` in its
own transaction, so the person gets the reconnect notice and the in-place
**Replace App-specific password** action. Later calls fail fast with the same
code until they replace it. Timeouts and network failures don't change the
connection.
