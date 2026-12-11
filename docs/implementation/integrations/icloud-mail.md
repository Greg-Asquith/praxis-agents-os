<!-- docs/implementation/integrations/icloud-mail.md -->

# iCloud Mail

iCloud Mail is a personal provider. Each person connects their own mailbox
with their iCloud Mail address and an app-specific password. Agents can list
folders, search, and read messages without marking them as read, and save
or change drafts. With approval each time, they send email and replies.
Backend paths are relative to `apps/api/`; frontend paths to `apps/web/`.

## Connection

- `integrations/icloud_mail/` declares `owner_scope="user"`,
  `auth_modes=("api_key",)`, and `required_form_fields=("account",
  "app_password")`, so it uses the personal pasted-secret flow in the
  [integration guide](README.md#connection-credentials). The account is the
  iCloud Mail address, not the Apple Account email: Apple refuses IMAP login
  for an Apple Account with no iCloud Mail, with the same response as a wrong
  password.
- Discovery logs in and creates one writable `icloud_mailbox` resource whose
  external ID is the address. A mailbox connected before sends shipped is
  read-only until its next discovery; until then the send and draft tools ask
  the person to refresh the connection. Discovery records the username form that worked
  (`login_form`: `name`, the part before `@`, or `address`) in the resource's
  `permissions_metadata`. Apple asks for the name part first, so the client
  tries that and falls back to the full address.
- Enable it by adding `icloud_mail` to `INTEGRATIONS_ENABLED_PROVIDERS`. It
  needs no settings or secrets of its own.

## Client

- `client.py` opens `imap.mail.me.com:993` with TLS and certificate
  verification, a 30-second timeout, and debug output off. The host and port
  are constants; neither a person nor an agent can choose them.
- Each call opens one session in a worker thread (`asyncio.to_thread`), runs
  its work, and logs out. A per-account limit allows three sessions at once in
  each process. Praxis talks to iCloud only when a tool, a picker, a preview,
  or discovery runs: no polling, IDLE, or sync.
- `ImapSession` is the command surface for reads. It opens folders with
  `EXAMINE`, never `SELECT`, and refuses any `FETCH` that would set `\Seen`
  (`BODY[...]` or `RFC822` without `.SIZE`). It has no `STORE`, `COPY`,
  `MOVE`, or `EXPUNGE`, so reading can't change a message.
- `SentSession` extends it with one write: an `APPEND` to the Sent folder,
  which it finds from `LIST`. Only `client.file_sent` opens one, after a send.
- `DraftsSession` extends it with the draft writes, and only the draft
  tools get one, through `client.write`. It finds the Drafts folder from
  `LIST` and takes no folder name, so it can `APPEND` to Drafts and remove one
  UID from Drafts and nothing else. The `FETCH` guard still applies.
- Sends open `smtp.mail.me.com:587`, upgrade with STARTTLS and certificate
  verification, and log in with the full address, as Apple's settings say.
  The same three-session limit covers IMAP and SMTP.
- Folder names travel in modified UTF-7 (`folders.py`). iCloud flags only
  Sent and Trash, so Inbox, Drafts, Archive, and Junk map by Apple's names.

## Tools

| Tool | IMAP commands | Notes |
| --- | --- | --- |
| `icloud_mail_list_folders` | `LIST "" "*"`, `STATUS (MESSAGES UNSEEN)` | Up to 200 selectable folders with their use. |
| `icloud_mail_search_messages` | `EXAMINE`, `UID SEARCH`, `UID FETCH` of headers with `BODY.PEEK` | Filters for sender, recipient, subject, text, dates, and unread. Newest arrival first, up to 25, no bodies. |
| `icloud_mail_read_message` | `EXAMINE`, `UID FETCH (BODY.PEEK[]<0.5000000>)` | Headers, text body up to 50,000 characters, and attachment names, types, and sizes. |
| `icloud_mail_send_message` | SMTP `MAIL`, `RCPT` per recipient, `DATA`, then `APPEND` to Sent | Approval every time. To, Cc, Bcc, subject, and an HTML body with a derived plain-text part. |
| `icloud_mail_reply_to_message` | `EXAMINE`, `UID FETCH` of reply headers with `BODY.PEEK`, then SMTP and `APPEND` to Sent | Approval every time. Goes to Reply-To or From, and with `reply_all` to the other recipients. |
| `icloud_mail_create_draft` | `LIST`, `APPEND` to Drafts with `\Draft \Seen` | Automatic by default. Nothing is sent. With `reply_to`, a reply draft in the original's conversation. |
| `icloud_mail_edit_draft` | `LIST`, `EXAMINE`, `UID FETCH (BODY.PEEK[])`, then `SELECT` Drafts, `APPEND`, `UID STORE +FLAGS.SILENT (\Deleted)`, `UID EXPUNGE` | Automatic by default. Changes the parts given and keeps the rest. |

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

## Sending

- Both send tools need one selected, writable mailbox and approval every time
  (`supports_auto=False`). The approval card shows the recipients, subject,
  and HTML body, and the person can change any field before approving. The
  body edits in the shared email editor, as it will be sent.
- A reply reads the original's `From`, `Reply-To`, `To`, `Cc`, `Subject`,
  `Message-ID`, and `References` with `BODY.PEEK`, so the original stays
  unread. The approval display works out the recipients: `Reply-To`, else
  `From`; with `reply_all`, the original's other To and Cc addresses; never
  the account's own address; and the original's recipients when the account
  sent it. The send uses the recipients the approver saw, read from the
  retained display (`approved_display_args`), not from the agent's arguments.
  Every field is editable. `message` and `reply_all` are approval review
  fields: after the approver changes either, the card offers **Check
  Recipients**, which works the recipients out again through the approval
  review route, and approval is refused until that check is done. To or Cc
  the approver typed are kept. The send refuses a message or `reply_all`
  that differs from the one shown.
  Only well-formed ASCII addresses from the headers become recipients. The
  subject gets `Re:` once, and `In-Reply-To` and `References` (the first and
  the latest nine) keep the reply in its conversation. The original isn't
  quoted.
- Recipients are one plain ASCII address each, at most 100 per field. Every
  final To, Cc, and Bcc address goes through `refuse_suppressed_recipients`
  before the connection opens, and the display flags listed addresses so the
  card blocks approval. Bcc travels in the SMTP envelope only, never in a
  header.
- The client names every recipient with `RCPT` before any data. If Apple
  refuses one, it resets the transaction, so nobody gets the email, and the
  result is `recipient_refused`. Any failure before `DATA` is a plain failure
  (`icloud_unavailable`, `send_refused`, or `reconnect_required`). So is a
  coded refusal of the message itself after `DATA` (`send_refused`): nothing
  was sent, and no copy is filed in Sent Messages. A timeout or
  dropped connection after the data went out is `unverified`: the email may
  have been sent, the runtime doesn't retry it, and the card asks the person to
  check Sent Messages.
- Each send carries a `Message-ID` derived from the run and tool call, on the
  account's domain. The audit trail records it with the recipient counts, never
  the subject, body, or addresses.
- HTML bodies are sanitised with the preview sanitiser, and the plain-text part
  is derived from that HTML (`services/integrations/outgoing_email.py`, shared
  with Gmail).
- Apple's SMTP server keeps no copy of what it sends (live check,
  2026-12-10), so after a send Praxis appends one to Sent Messages, marked
  read and with its `Bcc` header. It first searches the folder for the
  `Message-ID` and skips the append when the copy is already there. The email
  has gone by then, so a copy that can't be saved leaves the send `applied`
  with a note on the card, and the send is never repeated.
- The web module's `presenters/writes.tsx` renders both approvals and their
  outcomes, with no Open link because iCloud Mail has no web link for a
  message.

## Drafts

- Both draft tools need one selected, writable mailbox. Nothing is sent: the
  person reviews and sends the draft from iCloud Mail. No tool sends a saved
  draft. Both run automatically by default, as every provider's draft tool
  other than sending a draft does, and an operator can set either to
  approval.
- `icloud_mail_create_draft` builds the same MIME message as a send and
  appends it to Drafts with the `\Draft` and `\Seen` flags. A draft keeps
  `Bcc` as a header, which a send never does, and may have no recipients yet.
  With `reply_to`, the draft takes To, Cc, the `Re:` subject, `In-Reply-To`,
  and `References` from the original, read with `BODY.PEEK`, wherever the
  agent left them out. When the tool is set to approval, the card shows those
  values. Because nothing
  is sent, the save works them out again instead of using the retained
  display, and drafts aren't checked against Do Not Email.
- IMAP can't change a stored message, so `icloud_mail_edit_draft` reads the
  draft, applies the given fields over it, appends the result, and then
  removes the earlier draft with `UID EXPUNGE`, which leaves every other
  message alone. The new draft is saved first, so a failure in between leaves
  both. When the tool is set to approval, the card shows the whole draft as it
  will be saved.
- An edit refuses, before any write, a reference outside the Drafts folder
  (`not_a_draft`), a draft with attachments or inline images
  (`draft_has_attachments`), because rebuilding would drop them, and a body
  over 50,000 characters (`draft_too_long`). A plain-text draft becomes HTML
  paragraphs. Recipient display names aren't kept, only the addresses.
- When Apple reports `APPENDUID`, the result carries a reference to the saved
  draft, with a fixed label, for a later edit. An edit returns a new
  reference, because the replacement has a new UID.
- A failure before the first write command is a plain failure. A timeout or
  dropped connection after it is `unverified`, isn't retried, and asks the
  person to check Drafts. The audit trail records recipient counts and which
  fields an edit changed, never the subject, body, or addresses.
- The web module's `presenters/writes.tsx` renders both drafts with the same
  outcome view as sends, titled as a saved or updated draft.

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
code until they replace it. An SMTP login refusal does the same. Timeouts and
network failures don't change the connection.
