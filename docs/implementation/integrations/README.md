# Integration implementation guide

Read this for every integration change, then open the relevant provider
reference below. Read the
[packaging architecture](../../architecture/integration-packaging.md) before
adding providers or changing shared contracts. Backend paths are relative to
`apps/api/`; frontend paths to `apps/web/`.

## Provider references

Use these focused references for provider behaviour:

- [Google Ads](google-ads.md): keyword, campaign, and budget writes and presenters.
- [BigQuery](bigquery.md): discovery, schema cache, query bounds, and row scopes.
- [Google Analytics](google-analytics.md): property discovery and reporting.
- [Google Search Console](google-search-console.md): site routing and indexing writes.
- [Google Workspace](google-workspace.md): Google Cloud setup, the shared
  Google MCP layer and its connection health reasons, Google Drive and its
  Google Sheets reads, and the live qualification record. Calendar, Sheets
  edits, Docs, and Slides are pending.
- [iCloud Mail](icloud-mail.md): personal app-specific passwords,
  read-only IMAP folder, search, and read tools, approved SMTP sends and
  replies, and drafts.
- [iCloud Calendar](icloud-calendar.md): CalDAV discovery on Apple hosts,
  local recurrence expansion, event reads, and approved event writes.
- [Meta Ads](meta-ads.md): System User tokens, account discovery and overview,
  app-secret setup, object listing, change history, Insights with custom
  conversion names, and approved status and budget changes.
- [Notion](notion.md): personal grants, bounded reads, and approved writes.
- [Microsoft Graph](microsoft-graph.md): Entra connections, discovery, Outlook tools, SharePoint file tools, and Microsoft Teams meetings, transcripts, and attendance.

For Gmail and Airtable, follow the shared contracts here and the provider
packages under `apps/api/integrations/` and `apps/web/src/integrations/`.
For imported content, read [Knowledge Base sources](../knowledge-sources.md).

## Tools and operation runtime

The following contracts apply in this area:

- Provider packages keep each agent tool in its own module under a `tools/`
  tree. The tree may share schemas and provider-local helpers, while its
  `__init__.py` only composes exported definitions; do not accumulate a
  provider's catalogue in one `tools.py` module.
- Integration tools use the provider-neutral operation runtime under
  `services/integrations/`: context fan-out/targeting share one authorisation
  and failure-isolation loop, `run_audited_integration_operation` derives
  external-write durability from the registered `RuntimeToolDefinition`, and
  `serialize_fan_out_results` owns the safe provider-key/scope outer envelope
  and never publishes internal resource or connection UUIDs.
  `split_fan_out_tool_return` in `context/results.py` owns the model/transcript
  projection using the fixed `model_result` and `display_result` keys. Tools
  import it directly when they retain a richer transcript result. Providers
  return one `IntegrationAuditOutcome`, supply bounded pending detail for
  external writes, and subclass the shared result models only to narrow data.
  Every fixed integration tool declares an operation-specific output model;
  dynamic objects are limited to report/query rows and provider-defined record
  field values.
  Returned internal integration-write outcomes share the local mutation
  transaction; invocation completion follows its commit. Exception failure
  audits remain independent. External writes retain independent
  pending and terminal evidence.
  Pending integration-operation evidence contains requested intent only;
  successful writes must return the one canonical terminal detail with exactly
  aligned intent outcomes and concrete provider effects. Terminal operation
  rows also record execution latency and, when the shared retrying HTTP seam
  dispatched requests, the logical request and per-request attempt counts. Intent and effect
  counts are validated independently. There is no schema-version compatibility
  layer. The runtime rejects caller-supplied tool names or context bindings
  that do not match the actually dispatched definition, and outcomes must be
  terminal. An unverified terminal outcome is persisted before the outer
  fan-out reports `unverified_mutation`. When a tool supplies bounded,
  output-model-compatible per-item ambiguity evidence through
  `unverified_result`, the error entry retains that data without changing its
  unverified status.
  Public failure entries and operation audits preserve server-authored
  `IntegrationError.error_code` values matching `[a-z][a-z0-9_]{0,63}`.
  Uncoded or invalid codes use the exception class name. Ambiguous failures
  always use `unverified_mutation`. Provider response bodies must not supply
  recovery codes.
  A tool that runs one audited operation without the context fan-out lets
  provider errors escape to dispatch. Dispatch returns rejected or undispatched
  integration errors to the model as a retry instead of failing the run; keep
  `user_message` values bounded and free of credentials for that reason, and
  map errors the model can fix, such as an unknown resource name, to a specific
  `ModelRetry` in the tool.
  Provider reads needed to build pending evidence belong in the runner's
  preparation callback so their latency, retries, and failures remain part of
  the same audited operation. The pending row is written after preparation and
  immediately before the external mutation.
  A multi-step external write that learns a provider ID it later depends on,
  such as an upload session, calls `checkpoint_integration_operation` with an
  `IntegrationOperationCheckpoint` naming the requested item (`group_key` and
  `intent_index`) and up to eight provider IDs. The runner commits a pending
  row linked to the pending event and raises if it can't, so the dependent
  request is never sent. Only external writes can checkpoint. Terminal rows
  repeat the latest checkpoint per item under `checkpoints`. Run recovery
  lists any external write with no terminal row as uncertain, with its
  checkpoint IDs when it has them, whether or not an approval named it.
  Do not add provider-local audit runners, durability booleans, denial
  callbacks, fan-out serialisers, or copied outer result fields. A genuine
  one-request/many-context topology may retain a narrowly named adapter that
  delegates persistence to the shared runner.
- A tool that sends email calls `refuse_suppressed_recipients`
  (`services/email_suppressions/`) with every final To, Cc, and Bcc address
  inside its audited operation, before the provider's send request. It first
  rejects any recipient that isn't one plain address (`validate_bare_email`),
  because the check reads each value as one address. A listed
  address refuses the whole send with `error_code` `do_not_email`, so the
  refusal is audited and the agent sees which address to drop. Its approval
  display callback calls `flag_suppressed_recipients` for the recipients it
  can resolve, and its presenter passes the display to `doNotEmailProblem`
  (`apps/web/src/integrations/do-not-email.ts`) to block approval.
  `gmail_send_message`, the Outlook send tools, and the iCloud Mail send and
  reply tools do this; see
  [Do Not Email](../../architecture/governance.md#do-not-email).
- Declare an email body as an `html` approval field. Pending cards edit it in
  the shared email editor and settled cards show it in the shared preview
  frame, so Gmail, Outlook, and iCloud Mail need no body UI of their own; see
  [tool dispatch](../tool-dispatch.md).

## Transport safety and entity resolvers

`services/integrations/files/` provides workspace File source resolution,
bounded revision reads, and copy creation with durable storage reservations.
Provider packages use these operations and the published `FileReference`
type instead of importing private File, storage, or core resolver services.
It also checks a File against the revision an approval pinned and reads that
revision whole (`pinned_files`, `require_pinned_file`,
`read_pinned_file_source`). Providers retain their content policy and audited
operation scope. Copy creation requires the caller's audited transaction to cover the
File, conversation link, and success evidence.

The following contracts apply in this area:

- Every integration HTTP request declares its semantic transport policy as
  `read`, `idempotent_write`, or `mutation`; HTTP method and operation names
  never imply retry safety. Reads retain bounded retries. A mutation is never
  retried after an ambiguous attempt; only a received provider rejection, such
  as a 401 followed by credential refresh, can authorise a fresh attempt.
  Transport failures expose `not_dispatched`, `rejected`, or `ambiguous`
  disposition to the shared audit runner. Unknown mutation failures and
  in-flight cancellation are ambiguous, close correlated evidence as
  `unverified_mutation`, and must not be replayed automatically.
  Streamed requests buffer at most 64 KiB of error content before invoking
  provider error parsers. Oversized error bodies use the parser's fallback;
  status and retry headers remain available.
  Report retrieval can bound successful response streams by the retained JSON
  File byte limit. Report tools share one allowance across selected accounts,
  including normalised rows, account metadata, and error envelopes. Each
  account's response streams and pages use the remaining allowance. Overflow
  stops further pages and accounts, then fails the whole invocation, including
  nested Code Mode calls. Ordinary provider failures remain isolated per
  account. Source page sizes do not impose an application row cap; transcript
  previews are applied later.
- Provider packages keep each entity resolver in its own module under an
  `entity_resolvers/` tree, with one module per entity kind. The package
  `__init__.py` only composes exported resolver definitions so provider
  manifests stay concise as their catalogues grow.

## Connection credentials

OAuth packages declare wire behaviour and identity sources through
`OAuthProtocol`. The shared flow keeps state validation and bounded non-secret
connection metadata provider-neutral. A package authenticates its token
requests with a client secret or with `OAuthClientConfig.client_assertion`,
never both; see
[integration packaging](../../architecture/integration-packaging.md).

- Non-OAuth integration credentials remain secret references. Admins replace
  workspace API keys and service-account keys in place through
  `PUT /integrations/connections/{connection_id}/credential`; discovery
  validates the new version asynchronously. The local-only encrypted secret
  store uses `LOCAL_SECRET_STORE_PATH`, anchored to the API root and separate
  from `LOCAL_STORAGE_ROOT`. Application-managed secrets and externally
  provisioned references use the `workspaces/{workspace_id}/` namespace;
  unnamespaced legacy references may only be reused by the workspace of an
  existing connection.
- An API-key provider declared `owner_scope="user"` gives each person their
  own connection, as personal OAuth providers do. Any member who can edit
  connects it through `POST /integrations/connections/api-key`; workspace
  providers still need an owner or admin. The credential and connection get
  `owner_user_id`, and the pasted value is written under `users/{user_id}/`.
  A reference in that namespace resolves only when the resolving actor is that
  person, never through a workspace, so another member or an admin can't read,
  replace, disconnect, or use it. Personal connects and replacements accept a
  pasted value only, not a `secret_reference`. When the manifest's
  `required_form_fields` include `account`, the request must carry `account`
  (trimmed, at most 254 characters). It is stored as the credential's
  `external_principal_label`, and the principal fingerprint is the provider
  plus the case-folded account, so connecting the same account twice lists
  the earlier connection in `duplicate_of_connection_ids`. A replacement keeps
  that account and fingerprint. The connect dialog shows an **Email Address**
  field for these providers and hides key reuse. Production runtime identities must be able to create
  application-managed secret resources and manage their versions while
  remaining scoped to the provider's physical Praxis secret namespace.
- A disconnect deletes a pasted key from the secrets provider, and a
  replacement destroys the earlier version. Both act only on a name under the
  owner's namespace, the workspace's or the person's, that no other live
  credential uses. If the
  secrets provider refuses, the disconnect or replacement still completes, and
  a failed `secret_reference` audit row records the reference. Deleting a
  workspace revokes each of its connections the same way. Google Secret
  Manager destroys a version and the local store removes it. Azure Key Vault
  can't delete one version, so it disables it. AWS Secrets Manager removes the
  version's staging labels, and the version stays readable by its ID until
  AWS deletes unlabelled versions.
- A disconnect of an OAuth connection destroys the stored tokens. It calls
  the provider's revocation endpoint only when the package's `OAuthProtocol`
  declares `revoke_token` as `"access"` or `"refresh_or_access"`. The five
  Google packages and the Microsoft packages declare `"none"`. Google
  revokes a grant for every OAuth client in the Google Cloud project, so one
  revocation would end the person's other Google connections, in this
  deployment and in any other that shares the project. The Google packages
  build their configuration with `google_oauth_config`
  (`services/integrations/google_oauth.py`) and keep their own client ID and
  secret.
- After a local-only disconnect, the grant stays listed in the person's
  provider account until they remove it or the provider expires it. A
  manifest can set `oauth_access_url` to the page where the person removes
  it. `GET /integrations/providers` returns the URL, and the **Disconnect**
  dialog for an OAuth connection links to it. The Google packages set
  `https://myaccount.google.com/connections`.
- In **Integrations**, click **Remove** on a disconnected account to hide it
  from the list. `DELETE /integrations/connections/{connection_id}` requires
  a revoked connection and the same permissions as **Disconnect**. Removing a
  workspace connection hides it for everyone. Praxis keeps the audit history.
- An owner or admin of two workspaces can reuse a pasted key from one in the
  other. When the API-key or service-account dialog opens, it calls
  `GET /integrations/connections/reusable-keys?provider_key=`; **Use This
  Key** calls `POST /integrations/connections/reuse-key`. The server copies
  the value into the target workspace's own namespace, keeps the source's
  principal fingerprint and label, and starts the connection with no
  resources selected. See [security](../security.md#reuse-a-pasted-key).
- The replacement dialog calls `GET /integrations/connections/{connection_id}/copies`
  and, when other workspaces the person manages hold the same key, shows a
  ticked **Also Update {n} Other Workspaces** box. The `PUT` request then
  carries `update_copies: true`, and the response adds `copies_updated` and
  `copies_not_updated` (workspace ID and name). When any copy fails, the
  dialog stays open and names those workspaces.
- The create-workspace dialog shows **Use Connections From** when the person
  owns or administers another workspace. `POST /workspaces/` then carries
  `copy_connections_from_workspace_id`, and the server reuses each pasted key
  there, once per key. The response adds `connections_copied` and
  `connections_not_copied` (connection labels); when any copy fails, the
  dialog stays open and names them.
- When a provider refuses a pasted personal credential during a tool call,
  the provider calls `mark_credential_rejected`
  (`services/integrations/connections/`). It moves the connection to
  `needs_credential` in its own committed transaction, unless the credential
  was replaced meanwhile, so the person is notified and offered replacement.
  Discovery does the same for every pasted credential.
- When a provider refuses an OAuth refresh, `ensure_fresh_credential` moves
  the connection to `needs_reauth` in its own committed transaction. A
  package's `OAuthProtocol.classify_token_error` turns the token error body
  into a stable code, which becomes `status_reason`,
  `last_refresh_error_code`, and the audit row's `error_code`; the provider's
  description is never stored. The Google packages use
  `classify_google_token_error`: `invalid_grant` is
  `google_sign_in_expired` (`google_session_expired` with the
  `invalid_rapt` subtype), `admin_policy_enforced` is
  `google_admin_blocked`, and `invalid_client` or `unauthorized_client` is
  `google_client_rejected`. For the last two the connection row says that
  signing in again won't help and to ask whoever manages the deployment.
- The API runs discovery, so a connection's accounts appear without waiting for
  the worker. If the API stops during discovery, the job returns to the queue and
  the connection stays `discovery_pending`. Only the discovery timeout or a
  provider error records a failure.
- `run_discovery` makes no write and takes no lock on the connection row
  until the provider fetch, including any refresh, has finished, and it holds
  no database connection during the fetch. A refresh
  session that records a refusal would otherwise wait on the discovery
  transaction until the job times out. After a failed fetch, discovery
  reloads the connection and keeps a `needs_reauth` status and its reason;
  the run is recorded with `error_code="auth"`. A caller of
  `ensure_fresh_credential` must not hold an uncommitted write or lock on the
  connection row.
- A personal provider can contribute a `ReadOnlyResourceLookup` and a web
  `ResourceLookup` form for resources that discovery cannot list. The selection
  request accepts one optional `resource_address`. The server checks the
  delegated scope and asks the provider to verify the address before locking
  the connection. It checks the credential again before adding the resource
  to the enabled set. Discovery skips removal of this separate resource type.
- **Reconnect** signs an OAuth connection in again. It's the button on a
  connection in `needs_reauth` and a menu item on one in `active`,
  `degraded`, or `needs_resource_selection`. `POST
  /integrations/connections/oauth/start` with `connection_id` accepts those
  four statuses for an OAuth credential. From `needs_reauth` it moves the
  connection to `auth_pending`, as before. From a working status it changes
  nothing on the connection, audits `reconnect_started`, and signs
  `reconnect: true` into the OAuth state. With that claim the callback
  accepts any status except `revoked` and `auth_pending`, still requires
  the credential it read at the start, and requires the same account: the
  new principal must match the stored `principal_fingerprint` under one of
  the loaded root keys, so a key rotation doesn't refuse it. A different
  account fails with `error_code="different_account"`. A cancelled,
  refused, or failed reconnect records a failure audit row and leaves the
  status and the working credential alone. A successful one stores the new
  credential, destroys the old one, records `oauth_reconnected`, and queues
  discovery; chosen resources, context, and agent access stay because the
  connection keeps its ID.
- Integration recovery actions derive from the connection credential's
  `auth_mode`, never from the provider's supported-mode list. OAuth may offer
  sign-in/refresh; API-key and service-account connections offer obscured,
  in-place credential replacement. A connection in `needs_credential` shows
  it as a button. Any other connection that isn't revoked has it in the
  actions menu, so a working key can be swapped for one with more
  permissions; discovery then checks the new key and keeps the selected
  resources.

## Frontend package layout

Integration provider UI lives in `src/integrations/<provider>/`:

- `index.ts` is the `IntegrationUiModule` default export and the only file the
  registry imports. It declares the provider key, `Logo`, an optional
  `ConnectHelp` component, a `catalogDescription`, and the tool row presenters.
- `provider.ts` exports one `IntegrationProviderUi` object: the provider key,
  the short product name used in headings and sentences, the logo, the
  connection labels (`contextLabel`, `externalLabel`), the fallback card name,
  and an optional context-value formatter. Every presenter passes this object
  to a shared seam instead of repeating those values.
- `presenters/` holds tool row presenters, `components/` holds provider
  visuals including the logo, `lib/` holds non-visual parsers and detail
  builders, and `api/` holds TanStack Query operations (one per file) when the
  provider calls the API.

Follow this layout for new providers. A presenter's key is its tool name; a
presenter that serves several tools under one parser family sets an explicit
key.

## Shared presenter seams

Provider packages compose these root-level seams in `src/integrations/` and
never copy them. Root files are shared by design because the dependency rules
forbid one provider directory importing another.

- `provider-ui.tsx`: the `IntegrationProviderUi` type and
  `IntegrationToolHeading`, the logo-plus-title heading used by every card.
- `read-presenter.tsx`: `defineIntegrationReadPresenter` for fan-out reads
  (skeleton, envelope parsing, `FanOutShell` with the provider labels) and
  `defineIntegrationResultPresenter` for tools that return one document. Reads
  render nothing for failed or malformed activities so the default row shows
  the error. An optional `renderFailed` callback renders provider recovery
  details for failed entries inside a valid fan-out result. The result renderer
  receives the raw tool arguments as its third parameter; provider guards must
  validate them before use, such as when emphasising a literal search query.
- `write-presenter.tsx`: `defineIntegrationWriteVariant` and
  `createIntegrationWritePresenter`. This seam owns approval merging,
  validation precedence, provenance, lifecycle states, and settled fan-out
  rendering. Provider adapters own parsers, prompts, summaries, and outcome
  views. Outcome and failure renderers receive the parsed arguments, and
  failure renderers also receive whether the failure is confirmed or the
  outcome is unconfirmed. Missing, malformed, and unknown results show an
  Unconfirmed badge; confirmed failures and declines stay distinct. Detailed
  unverified evidence requires `renderUnverifiedOutcome`; a provider that
  reports a failed outcome inside a successful entry supplies `settledFailure`,
  one whose result mixes applied and failed items supplies `settledPartial` to
  show a Partly Done badge, and one that accepts unverified evidence inside a
  successful entry supplies `settledUnverified`.
- `write-copy.ts`: `integrationWriteCopy(provider, { verb, object, effect })`
  produces every lifecycle sentence (heading, approval title and labels,
  progress and waiting labels, declined, failed, empty, malformed, unverified,
  and aria labels). Variants pass a `copy` spec and override single strings
  only when a template reads wrong; `check` replaces the closing "Check
  <provider> before taking further action." sentence; `destructive` switches
  the approval title to "Permanently <verb> <object>".
- `tool-details.ts`: `stringArg`, `numberArg`, `booleanArg`, `stringListArg`,
  and the `stringDetail`, `numberDetail`, `listDetail`, `compactDetails`
  builders for the card details popover.
- `connect-help.tsx`: `ConnectHelpCards` renders a provider's setup guidance
  from a list of icon, title, and body items. `microsoft-connect-help.tsx`
  is the shared Microsoft variant.

The seams build on the engine-owned kits in `src/components/tool-ui/`:
`FanOutShell`, `ToolResultCard`, `EmptyResult`, `DetailList`, `MessageList`,
`MessageFlags` (unread, importance, and attachment badges), and
`MessageHeaderRows`, `MessageWriteOutcome` for mail-shaped write receipts,
and `prefetchProviderPreview` for warming provider content previews. Add kit
logic there, not in a provider package.
