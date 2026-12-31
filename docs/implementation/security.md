<!-- docs/implementation/security.md -->

# Authentication, encryption, and audit

Read this before changing authentication, invitations, encryption rotation,
or audit persistence. Also read the
[threat model](../architecture/threat-model.md). Backend paths are relative
to `apps/api/`; frontend paths to `apps/web/`.

## Authentication and request handling

The following contracts apply in this area:

- Auth accepts the `session` cookie first, then `Authorization: Bearer`;
  internal HS256 JWTs authenticate scheduled runs and are pinned to their
  workspace.
- The active workspace resolves from the `X-Workspace` header via membership
  lookup; RBAC uses the `require_role`/`require_owner`/`require_editor`/
  `require_read` dependencies.
- CSRF is enforced when a session cookie is present (Origin check plus
  HMAC-signed `X-CSRF-Token`). Auth rate limits are Postgres-backed and
  fail closed. General requests consume minute and hour budgets counted in
  API process memory, which is exact while the API runs as one instance
  (`maxScale: 1`) and resets on restart. Login failures consume a
  client-IP-and-account budget while
  successful logins don't; pre-account TOTP and OAuth failures use separate
  per-flow IP buckets that don't block requests with a resolved account;
  registration and password reset remain per IP.
  Trust forwarded client IPs only from `TRUSTED_PROXY_CIDRS`. Keep Argon2
  work on the async `User` helpers so it runs outside the event loop. Do not
  widen exempt lists casually.
- A 2FA step-up retires its partial session with one compare-and-set
  `UPDATE ... RETURNING` before it creates the full session, so concurrent
  verifications of one partial session mint one session. TOTP codes use a
  compare-and-set on `last_totp_counter`. A backup-code attempt re-reads the
  user `FOR UPDATE` and holds the lock until the consumed list commits, so
  each code works once. On a failed attempt, `verify_totp` rolls back to
  release that lock before the failure counter locks the user in its own
  session.
- Deactivating a user (`services/users/update_user.py`) revokes all their
  sessions in the same transaction, so reactivation doesn't revive them.
- OAuth login state is bound to the initiating browser with a short-lived,
  HttpOnly, host-only cookie. Keep that check at the API callback boundary.
- Sign-in and account linking share each provider's single registered
  redirect URI (`/oauth/callback`). The web callback route sits outside the
  signed-out gate and reads the state `type` to choose the flow: link state
  completes linking for the signed-in user, which the API checks against the
  state's `user_id`. Login state still sends a signed-in user to `/`.
- Workspace invitations are delivered only through the operator-shared link;
  invitations send no email and create no in-app notification. A pending,
  unexpired invitation permits account creation while `ALLOW_SIGNUP=false`:
  OAuth matches a provider-verified email (Google, GitHub's verified-email
  result, or Microsoft UPN), while password registration requires the raw
  invitation token. Full OAuth sign-in auto-accepts matching invitations.
- Invitation acceptance writes its workspace audit event under the invited
  workspace's tenant context, then restores the caller's context. Membership
  and audit commit together. An audit failure rolls back acceptance; automatic
  sign-in acceptance skips that invitation and continues with the others.
- Creating an invitation for the same workspace and email revokes an expired,
  unaccepted invitation before issuing a fresh link. Both operations share a
  transaction and retain their audit records. The old link stays invalid.
  Unexpired pending invitations still prevent duplicates. The pending list
  excludes expired invitations.
- When `ARTIFACT_ORIGIN` is set, `ArtifactHostMiddleware` partitions routes by
  host: the artifact host serves only `/artifacts/view/*`,
  `/artifacts/shared/*`, and `/artifacts/files/*` (signed HTML file views), and
  every other host refuses those paths.
- Outside local environments, settings validation rejects
  `RATE_LIMIT_ENABLED=false`. The limiter also counts the daily limits for
  widget and Artifact reads, changes, and model calls, so turning it off would
  remove them.
- Outside local environments, artifact sharing requires, by default, an HTTPS
  `ARTIFACT_ORIGIN` on a separate registrable domain
  that `COOKIE_DOMAIN` doesn't cover. To serve share links from the app domain
  instead, set `ARTIFACT_ALLOW_APP_DOMAIN=true`. `ARTIFACT_ORIGIN` can then be
  empty, so `APP_BASE_URL` (which must use HTTPS) serves share links, or a
  same-site HTTPS host. It can't use the `APP_BASE_URL` or `FRONTEND_URL` host,
  because the host partition would refuse every API route there. Previews then
  use `APP_BASE_URL` too. Outside local, the API logs a startup warning while
  the setting is on.
- `ARTIFACT_ALLOW_APP_DOMAIN` removes only the separate-site layer. Every
  artifact response keeps its CSP `sandbox` without `allow-same-origin`, so the
  document has an opaque origin and can't read app cookies or storage, call
  the API, or register a service worker. HTML responses also allow downloads,
  printing, and new tabs (`allow-downloads`, `allow-modals`, `allow-popups`,
  `allow-popups-to-escape-sandbox`); see
  [storage and files](storage-and-files.md#artifacts-web-ui). Markdown and CSV
  open as rendered pages under a bare `sandbox` with no script source.
  Widgets run under `sandbox allow-scripts` alone. HTML artifacts also keep
  `connect-src 'none'` and `form-action 'none'`, with `no-referrer`,
  `no-store`, and `nosniff`. The remaining risks are these:
  - **Domain reputation.** A hostile or phishing-style artifact on the main
    domain can get that domain flagged by safe-browsing lists, which affects
    the app too.
  - **Brand trust.** A shared page on the main domain looks like official
    product content.
  - **Single-layer isolation.** The CSP sandbox is the only barrier. Any change
    that adds `allow-same-origin`, loosens `connect-src`, or serves an artifact
    without the serving headers becomes a same-origin compromise. The exact
    CSP assertions in the artifact route tests guard this.
- Call a connected account without an agent run only through
  `services/integrations/account_reads/`, and only to read. The
  [design note](../architecture/account-reads-without-a-run.md) lists the checks,
  limits, and audit event each read needs.
- Preserve auditability for sensitive operations. Workspace, security,
  approval, credential, notification, and schedule flows should leave enough
  context to debug later.

## Remove workspace members

In **Workspace Settings > Members**, workspace owners, admins, and super
admins can click **Remove** beside another member and confirm the person
and workspace. Super admins must belong to the workspace, regardless of
their workspace role. Personal workspaces have no removal controls.
The Members table does not offer self-removal.

The existing `DELETE /api/v1/workspaces/{workspace_id}/memberships/{membership_id}`
endpoint removes the membership and clears that workspace as the person's
default. It retains their account, other workspace memberships, and existing
workspace content. The member list refreshes after removal. Failed requests
keep the confirmation open with the API error.

The API rejects removal of the last active owner and changes to personal
workspaces. It records workspace audit and security events. Ordinary members
and read-only members can leave through this endpoint, but cannot remove
other members.

## Workspace member and invitation tables

The **Members** and **Invitations** tabs show 10 records per page. Search and
sorting cover the full list, including records beyond the first API page.
Members can be searched by name, email, or role. Invitations can be searched
by email or role. Both tables offer sorting on desktop and mobile.

In **Workspace Settings > Invitations**, owners and admins of team workspaces
can click **Revoke** and confirm the email and workspace. The existing
`DELETE /api/v1/workspaces/{workspace_id}/invitations/{invitation_id}` endpoint
invalidates the invitation link and records workspace audit and security events.
The invitation list refreshes after revocation. Failed requests keep the
confirmation open with the API error. Changing workspace or losing management
access closes the confirmation and prevents its submission.

## Microsoft login tenant

`MICROSOFT_AZURE_TENANT_ID` selects the tenant for Microsoft login authorisation,
code exchange, and token refresh.
For a single-tenant Entra application, set it to the application's Directory
(tenant) ID or tenant domain. Its default is `common`; `organizations` and
`consumers` are also supported when they match the application's account types.
An explicit blank value or URL is rejected during settings validation.

This login setting is independent of `MICROSOFT_GRAPH_TENANT`, which configures
the separate Microsoft Graph integration applications. Locally, set it in
`apps/api/.env` and restart the API. On Cloud Run, use the
[runtime secret binding](../../deploy/gcp/README.md) for this value.

## Return paths

Protected-route redirects preserve a validated same-origin relative path in
the `redirect` search parameter. Login, registration, OAuth state/callback,
and post-TOTP navigation must carry that value; invalid or absolute targets
fall back to `/`. Invitation registration also derives its token only from a
validated `/invitations/accept?token=...` return path.

## Audit retention and correlation

The following contracts apply in this area:

- Append-only `audit_events` and `security_events` are retained through
  independent system jobs. Their settings default to 400 days, production
  rejects values below 400, and staging may explicitly use a shorter positive
  window such as 90 days. The sweepers delete only rows strictly older than a
  cutoff computed once per run, work in bounded batches with immediate
  continuation when capped, and record deletion counts in the completed job
  payload without emitting replacement audit events.
- Audit roll-up correlation is materialised in trigger-owned
  `audit_rollup_run_id` and `audit_rollup_tool_call_id` columns. The trigger
  derives the run ID from `details`, uses `resource_id` for tool calls and
  `details.tool_call_id` for integration-resource events, and leaves incomplete
  or unrelated identities outside the partial composite index. Writers must not
  treat those columns as inputs or weaken the `(workspace_id, run_id,
  tool_call_id)` lookup contract.

## Encryption rotation

Application encryption uses a newest-first Fernet key ring loaded from
`ENCRYPTION_KEYS` or the configured secret provider via
`ENCRYPTION_KEYS_SECRET_NAME`. API and worker startup load the ring before
serving work. Manual `security.converge_application_encryption` jobs rotate
all durable user/TOTP/OAuth ciphertext in locked batches; a check pass must
report zero stale and undecryptable values before an old key is removed, and
both modes retain their count reports in the global audit log.

## Reuse a pasted key

An owner or admin can connect BigQuery, Google Analytics, Google Ads, Meta
Ads, or Airtable with a pasted key they've already added in another
workspace. The rule has these parts:

- The person must be an owner or admin of both workspaces when they click.
  The route checks the target workspace. A maintenance-session query checks
  the source, with the membership predicate inside the same query that loads
  the credential, so no row from a workspace they don't manage is read. A
  super admin gets no extra reach.
- Only workspace connections with a live `api_key` or `service_account`
  credential qualify. The connection status can't be `revoked`,
  `needs_credential`, or `error`, and the secret must sit under the source
  workspace's own namespace. Every miss returns the same not-found.
- The server resolves the source secret in memory and writes the value under
  the target workspace's namespace with a new name. No secret is shared, and
  row-level security doesn't change. The copy keeps the source's principal
  fingerprint, so duplicate warnings still work.
- Nothing the source selected comes across: no resources, table scopes,
  context groups, or webhooks.
- The target workspace's audit log records the new connection with
  `reused_from_connection_id` and `reused_from_workspace_id`. The source
  workspace's audit log records the copy with the person and the target
  workspace. Neither row holds the value.
- A copy outlives the role that allowed it, and disconnecting one copy leaves
  the others working.
- Replacing a key can update its copies too. The replacement dialog lists the
  other workspaces the person still manages that hold the same key, through
  the same maintenance-session query, matched on provider, auth mode, and
  principal fingerprint. A copy whose key stopped working still counts, so a
  replacement can repair it. A workspace where the person is no longer an
  owner or admin isn't listed, counted, or updated. Each copy is updated in
  its own savepoint inside that workspace's tenant context: a new version
  under that workspace's secret name, the replaced credential's fingerprint
  and label, queued discovery, and an audit row that names the person and
  the connection they replaced. One failed copy doesn't stop the others, and
  the response names the workspaces that weren't updated. A replacement from
  an operator-supplied secret reference can't update copies.
- A new workspace can start with copies of every pasted key in another
  workspace (`copy_connections_from_workspace_id` on `POST /workspaces/`).
  The person must be an owner or admin of that workspace; the check runs
  before the workspace is created, and a refusal creates nothing. Each key
  is copied once through the same path as **Use This Key**, so the same
  predicate, namespace, audit, and nothing-selected rules hold. A failed copy
  is logged and named in the response; it doesn't stop the workspace or the
  other copies.

A disconnect deletes the key from the secrets provider, and a replacement
destroys the earlier version; see the
[integration guide](integrations/README.md).

## Disconnect a Google connection

A disconnect destroys the stored access and refresh tokens and sends no
request to Google. Google revokes a grant for every OAuth client in the
Google Cloud project, so a revocation from one connection would end every
other Google connection for that account. Without its tokens, the deployment
can't use the grant. The grant stays listed in the person's Google account
until they remove it on their Google account's connections page, which the
**Disconnect** dialog links to, or until Google expires the unused refresh
token. Deleting a workspace or a person follows the same rule.

## Personal pasted credentials

An API-key provider declared `owner_scope="user"` stores each person's
password or key under `users/{user_id}/`. These rules keep it theirs:

- `authorize_secret_reference` resolves a name in that namespace only for the
  person it names. A workspace ID never authorises it, so an admin in the
  same workspace gets a refusal even with the exact reference.
- The connection and credential carry `owner_user_id` and no workspace owner.
  Connection lookups, credential loading for tools, replacement, and
  disconnect all return not-found to anyone else.
- Personal connects and replacements take a pasted value only, never an
  externally provisioned `secret_reference`, and personal connections are
  never offered for key reuse.

## Integration audit presentation

Integration-operation audit detail parses only the canonical pending/terminal
contract. Pending intent must not imply an outcome. Terminal summaries use
one intent-count line with status badges; concrete effect counts stay in the
evidence contract and item detail instead of creating a second operator-facing
summary. Humanise machine tokens such as reason codes before display.

## Audit log presentation

The workspace audit log shows five columns: time, who, what happened, app, and
outcome. The web app derives them from the stored
event, so writers keep recording the same fields. The following rules apply:

- A tool call belongs to the agent that made it, with the run's user shown as
  the person it worked for. People are named from the workspace member list
  before the stored actor label, because writers store either a name or an
  email address.
- The app column names an integration provider. Every other provider, and
  every event without one, shows as **System**, so a white-labelled deployment
  never shows a product name.
- The list accepts `search`, `actor_kind` (`person`, `agent`, or `automatic`),
  `system_only`, `needs_attention`, and `hide_routine_automatic`. The default
  view covers the last seven days and sets `hide_routine_automatic`, which
  drops successful background upkeep by service and system actors: connection
  and credential refreshes, secret reads, memory maintenance, notifications,
  and run bookkeeping. Failed upkeep stays visible, and so does every other
  automatic event, such as an outside read of a shared artifact or a mail
  merge send.
- `search` matches the names the log shows: a person's name or email address,
  an agent's name, a tool's label, and an app's display name, as well as the
  stored summary. It doesn't match the reworded action of an event that has no
  tool, such as **Updated Agent**.
- Event details open in a centred popover over a dimmed page, and lead with
  the integration operation detail when the event has one.
- The detail read returns `conversation_id` only when the reader could open
  that conversation: they own it, or it is shared with the workspace. Another
  member's private conversation is never linked.

## Conversation audience

Private conversations remain owner-readable, including for workspace managers.
Explicit workspace sharing permits active members to read an eligible root
chat through a safe display projection. Sharing never grants execution,
approval, integration, or delegated-child access. Personal-workspace sharing
is rejected. Owner departure does not transfer ownership or remove an existing
share; membership removal prevents further reads.

Share and revoke transitions require normal authentication and CSRF protection.
They lock the conversation and use the strict audit writer in the same
transaction. Audit failure rolls back the visibility change. Routine audit
operations retain their existing best-effort behaviour. Confirmed viewer access
loss clears cached content. See the [sharing decision](../architecture/workspace-chat-sharing.md).

## Platform content audit contract

`services/audit_events/platform_content_events.py` defines strict global events
for Knowledge, Files, and Artifacts. They require a maintenance transaction and
remain hidden from workspace audit queries. The writer records actor identity,
resource identity, operation, revision IDs, and bounded changed-field names.
Optional source workspace, resource, and revision IDs stay in the restricted
event rather than the published resource response. Content, credentials, and
signed URLs are not accepted detail fields.

Lifecycle events require a configured super admin. The `publish_revision`
Artifact event additionally admits an active workspace editor for the matching
published Artifact, recording the editor as the actor. This represents a save
that immediately publishes a new version to every workspace. Audit failures
propagate so the caller's maintenance transaction rolls back. Platform Knowledge
management uses strict events for creation, updates, reprocessing, publication,
withdrawal, and deletion. Its jobs revalidate active super-admin authority and
the expected unpublished document version before saving results. Artifact
management APIs use live user and membership locks, parent locks, and expected
version checks. Published edits and restores commit their immutable revision,
publication pointers, and strict audit together. Draft lifecycle operations
remain super-admin-only. Source provenance is restricted to the global audit.
Platform File management uses this strict writer for draft confirmation,
metadata edits, restoration, publication, withdrawal, and deletion. Each event
commits in the same maintenance transaction as its mutation. Ordinary skill
audit handling is unchanged.

Published platform Artifact edits requested through an agent use the same save
service and strict global audit. The run's initiating user supplies authority;
an agent creator, delegate, or approval cannot add permissions. Runtime writes
recheck an active editor role under the final authority lock, including for
super admins, because agent execution retains its workspace role boundary.
The reviewed version remains unchanged through approval. Withdrawal or a stale
version prevents the save.

Signed Artifact view capabilities bind the requesting workspace, resource scope,
parent, immutable version, and expiry under a dedicated v2 HMAC purpose. The
serving route verifies the signature before setting tenant context and querying
the exact visible parent and version. Platform publication grants no anonymous
share. Host isolation and rendering headers retain their existing policy.
