# Integration provider packaging

- **Status:** Living document that applies to every provider.
- **Rule:** Implementation work follows this note. Record any deviation in
  this note in the same pull request. Every provider follows the checklist in
  section 8. A provider that needs edits
  outside its own package (beyond the four named shared edit points
  named in section 8) is an architecture regression and a review failure.
- This note contains **structure, not product scope**. What each provider
  does is its plan's business; where its code lives and what it may touch
  is this note's.

## 1. The problem this solves

A tightly coupled integration architecture increases the impact of each
change. When integrations share modules, every deployment carries every
provider and each provider change requires broad regression testing. Praxis is
designed to support many providers, while each customer may enable a different
subset. Without a packaging rule, the registry becomes difficult to maintain.

Goals, in priority order:

1. **Adding the next provider changes only its package**, plus the four named
   shared edit points in section 8 when applicable. Don't add changes to
   unnamed shared files.
2. **Per-deployment enablement**: a deployment that wants only Gmail runs
   only Gmail — disabled providers contribute no tools, no manifest
   entries, no provider cards, no UI bytes.
3. **Change isolation:** A provider's bugs, dependencies, and tests
   are contained in its package. Provider→provider imports are forbidden.
4. **No governance regression**: policy, approvals, audit, and credential
   handling stay centralized. Packaging distributes
   _contribution_, never _enforcement_.

## 2. Principles

1. **One registry, one choke point — modular population.** There is still
   exactly one `RUNTIME_TOOL_CATALOG`, one dispatch choke point, one
   provider-manifest map, one credential service, one OAuth engine, one
   discovery harness. Provider packages _contribute entries_ to these; they
   never fork or wrap them. Interconnection is the failure mode, not
   centralization — a single audited dispatch seam is a feature.
2. **Default-first UI.** Every provider tool must ship a complete
   server-declared `ToolPresentation` (icon, status labels, arg/result
   fields, approval copy). The web app's declarative default row renders
   any provider tool acceptably with **zero** provider frontend code.
   Custom web UI per provider is opt-in polish for the few tools that earn
   it (rich previews, domain widgets) — the expectation is that most
   providers ship none. This, more than any packaging mechanism, is what
   keeps the tool-UI registry from becoming a monolith.
3. **Dependency direction is law.** Core never imports a specific
   provider; providers import only published core seams; providers never
   import each other. Both sides enforce this mechanically (§4.6, §5.5),
   not by convention.
4. **Enablement has two layers**, checked in order:
   - _Install time:_ Provider software development kit (SDK) dependencies are per-provider optional
     extras (`pyproject.toml`); the base install carries none. (v1
     providers are REST-over-httpx2 and need no extras; the pattern
     exists for the first SDK-needing provider.)
   - _Startup:_ `INTEGRATIONS_ENABLED_PROVIDERS` names the
     provider packages to load. An unlisted provider isn't imported, so it has no manifest
     entry, no tools, no catalog presence, invisible to the product.
     There is deliberately no second per-provider enable flag or manifest
     availability gate: a provider is either named in the boot allowlist or it
     is absent. Required deployment configuration is validated fail-fast when
     the provider's operational slice lands. Workspace-level provider toggles
     remain a future slice of the existing `is_tool_allowed` seam.
5. **Providers use existing protocols.** Provider tools flow through the
   existing SSE events (`tool.call`/`tool.result`/`tool.approval_required`)
   and the existing presentation schema. Adding SSE event types or
   presentation field formats is a platform change with its own review,
   never something a provider does in passing.
6. **Model output and transcript evidence may differ only through the governed
   public-result seam.** A tool may return Pydantic AI `ToolReturn` metadata
   named `public_result` when an operator needs complete bounded evidence that
   is too large for model context. The tool must declare
   `max_public_result_chars`; dispatch converts the value to JSON-safe data,
   redacts sensitive-key values, validates it against the tool's output model,
   and rejects it above the declared budget before Pydantic AI persists or
   streams it. The ordinary `return_value` remains the only model-visible
   result. Provider code owns safe row construction; core owns enforcement.
7. **Provider-scoped references are provider-native.** A scoped reference
   serializes the provider-owned scope and entity IDs needed to reuse it (for
   example Google Ads customer + campaign/shared-set ID, Gmail mailbox +
   message ID, or Airtable base + table + record ID). It never serializes a
   Praxis integration-resource or connection UUID. At execution and approval
   resume, the shared context runtime resolves the provider scope through the
   canonical active context; unavailable scopes fail closed. Active-context
   resolution deterministically consolidates duplicate provider resources
   before tool execution.
   Internal UUIDs remain server-side for credentials, authorization, cursors,
   and audit evidence.
8. **Fixed integration outputs are concrete contracts.** Every integration
   tool declares an operation-specific Pydantic output model. Free-form object
   values are confined to provider/query-defined leaves such as report rows,
   BigQuery rows, and Airtable record fields. The shared fan-out envelope
   publishes provider key, provider scope, display name, status, data, and
   bounded error fields only; it never publishes connection/resource UUIDs.

## 3. What stays centralized (deliberately)

| Concern                                                                            | Owner                                            | Why it must not fragment                                                                                                            |
| ---------------------------------------------------------------------------------- | ------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------- |
| Tool contract, registry, dispatch, audit, approvals, envelopes                     | `services/agents/runtime/tools/` + `dispatch.py` | one policy/audit surface                                                                                                            |
| Provider manifest contract + registration                                          | `services/integrations/manifest.py`              | one catalog the routes/UI read                                                                                                      |
| Credential storage, encryption, refresh locking, crypto-shred                      | `services/integrations/credentials/`             | security-critical, identical per provider                                                                                           |
| Secrets provider abstraction                                                       | `services/secrets/`                              | governance §5                                                                                                                       |
| OAuth connect flows, api-key connect, state signing                                | `routes/integrations/` + engine services         | one hardened flow, parameterized by manifest                                                                                        |
| Pasted-key reuse and copy replacement across workspaces, key removal on disconnect | `services/integrations/connections/`             | one membership-checked maintenance read; provider packages never copy or delete secrets                                             |
| Discovery job harness, status machine, sweeps                                      | `services/integrations/discovery/`               | one lifecycle; providers supply only `discover_resources`                                                                           |
| Active-context resolution + provider-native targeting + safe fan-out               | `services/integrations/context/`                 | one place that maps public provider scopes to exactly one authorized internal resource and publishes results without platform UUIDs |
| SSE protocol, `ToolActivity` shape, presentation schema, public-result enforcement | stream/protocol + tool contract                  | stale-client safety; closed vocabularies; bounded transcript evidence                                                               |

The presentation field-format vocabulary is closed:
`text`, `multiline`, `markdown`, `html`, `bytes`, `datetime`, `boolean`,
`url`, `list`, `number`, `keyvalue`, `records`, `entity`, and
`entity_list`. The platform-owned `records` format is argument-only and uses
server-declared scalar columns; providers may consume it but cannot extend its
row shape, column types, or rendering contract inside a provider package.
Record fields may declare a platform-bounded `min_rows`, and each declared
column may be marked `required`; approval preflight enforces those constraints
before a deferred tool resumes.

The platform also supports `scalar_or_list` record cells for provider filters
whose value type depends on an operator. These cells preserve text, finite
numbers, and lists of those scalars through review and resume. They reject
objects and booleans. Optional record fields may be omitted or null.

`ToolPresentation.form_schema` carries optional provider-owned JSON Schema in
the existing tool-presentations response. Custom forms consume backend choices,
defaults, and limits without copying provider catalogues into the web app.
Provider-specific `x-` annotations stay inside the provider presenter. This
platform extension adds no provider branches to shared rendering or dispatch.
Editable-field declarations and server validation still govern approval.

A provider package supplies: manifest data, a discovery function,
operation clients, one-module-per-tool definitions (with bindings and presentations),
optional preview definitions, tests — and optionally a small web UI module.

## 4. Backend layout

### 4.1 The package namespace

```
apps/api/integrations/
  __init__.py            # namespace only — no imports of provider packages
  gmail/
    __init__.py          # exports PROVIDER: IntegrationProviderPlugin
    manifest.py          # the IntegrationProviderManifest entry (data)
    client.py            # thin async client over httpx2 + semantic request policy
    discover_resources.py
    operations/          # one service op per file (AGENTS.md rule applies)
      search_messages.py
      read_message.py
      send_message.py
    tools/
      __init__.py        # composes exported definitions only
      schemas.py         # provider tool-result contracts
      utils.py           # shared bindings and provider-local helpers
      search_messages.py # one RuntimeToolDefinition per module
      read_message.py
      send_message.py
  google_ads/            # same shape
  airtable/              # same shape
  bigquery/              # same shape
```

`integrations/` is a top-level package beside `services/`, `routes/`,
`models/` — deliberately _outside_ `services/` so the import laws in §4.6
are a package boundary, not a subdirectory convention. Tests mirror it at
`apps/api/tests/integrations/PROVIDER_KEY/`.

### 4.2 The plugin contract

`services/integrations/plugin.py`:

```python
@dataclass(frozen=True)
class IntegrationDiscoveryResult:
    resources: Sequence[DiscoveredIntegrationResource]
    degraded_reason: str | None = None


@dataclass(frozen=True)
class ExternalPrincipal:
    external_id: str
    label: str | None
    connection_metadata: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class OAuthProtocol:
    authorization_params: tuple[tuple[str, str], ...]
    scope_parameter: bool
    scope_separator: str
    pkce: Literal["s256", "none"]
    token_auth: Literal["client_secret_post", "client_secret_basic"]
    token_encoding: Literal["form", "json"]
    identity_source: Literal["google_userinfo", "provider"]
    extract_identity: Callable[[dict[str, Any]], ExternalPrincipal] | None
    fetch_identity: Callable[[str], Awaitable[ExternalPrincipal]] | None
    request_headers: tuple[tuple[str, str], ...]
    revoke_token: Literal["refresh_or_access", "access", "none"]
    scope_resource_prefix: str
    classify_token_error: Callable[[dict[str, Any]], str | None] | None


@dataclass(frozen=True)
class IntegrationProviderPlugin:
    manifest: IntegrationProviderManifest
    discover_resources: DiscoverResourcesFn | None  # required iff manifest.requires_discovery
    metadata_sync_job_kind: str | None = None       # provider-owned metadata handler
    oauth_config: OAuthConfigFn | None = None
    tool_definitions: tuple[RuntimeToolDefinition, ...] = ()
    preview_definitions: tuple[IntegrationPreviewDefinition, ...] = ()
    file_source_definitions: tuple[IntegrationFileSourceDefinition, ...] = ()
    entity_resolvers: tuple[EntityResolverDefinition, ...] = ()
    event_definition: IntegrationEventDefinition | None = None
    table_scope_adapter: TableScopeAdapter | None = None
    knowledge_source: IntegrationKnowledgeSourceDefinition | None = None
    mail_merge: IntegrationMailMergeDefinition | None = None  # merge sender
```

`OAuthClientConfig.protocol` declares each provider's authorization
parameters, scope behavior, Proof Key for Code Exchange (PKCE) mode, token
authentication and encoding, identity source, request headers, and revocation
token choice. Its defaults preserve the Google provider wire contract. A
provider can supply identity extraction from the token response and must also
supply access-token identity fetching when it owns identity resolution.
Providers whose authorization server has no revocation endpoint, or whose
revocation ends grants that other connections share, declare
`revoke_token="none"` and leave `OAuthClientConfig.revoke_url` blank. Google
packages are the second case and take their configuration from
`google_oauth_config` in `services/integrations/google_oauth.py`. Every
other OAuth provider must declare a revocation URL. A resource-prefixed scope
response uses `scope_resource_prefix`; the callback strips the prefix and
matches scopes without case sensitivity while preserving manifest spelling.
`classify_token_error` can map a provider error body to a stable recovery code
without exposing provider-controlled error text.

`OAuthClientConfig.client_assertion` is an optional async function that
returns a signed token proving the application's identity. When a provider
sets it, the code exchange and every refresh send `client_id`,
`client_assertion_type`, and `client_assertion` in the token request body
and send no client secret. The engine calls the function once for each token
request and doesn't cache, store, or log the result. The loader rejects a
provider that sets both a client secret and a client assertion, and one
whose protocol uses `client_secret_basic`. The provider catalogue reports
OAuth as configured when the client ID, the redirect URI, and either
credential are present.

The Microsoft Graph packages set the field when their
`<PREFIX>_OAUTH_CREDENTIAL` setting is `gcp_federated`. The assertion is a
Google ID token for the service account the process runs as, with the
audience `api://AzureADTokenExchange`, which the Entra application trusts
through a federated credential. `core/cloud_identity/gcp_metadata.py`
fetches the token and is provider-neutral; the isolated service clients use
the same helper. On Google Cloud this mode is the recommended setup:
`deploy/entra/register-apps.sh --federate` adds one federated credential for
the API service account and one for the worker's, and the deploy script
passes the setting to both processes. Local development uses `client_secret`.

A mail provider's `mail_merge` definition opens a sender for one personal
connection and names the scopes a merge needs. The sender creates a draft,
sends it, and checks a stored draft after a crash, so the platform's
background job can send merges without importing provider packages. See
[Mail merge](../implementation/mail-merge.md).

A discovery function normally returns its resource sequence directly. If a
provider can return useful resources after a bounded partial failure, it returns
`IntegrationDiscoveryResult` with a stable snake-case reason. The shared
discovery runner reconciles those resources and marks the connection degraded.
The result can name parent external IDs whose existing child resources the
runner must preserve because their provider lookup failed. Authentication
failures remain fatal so the runner can refresh or reject the credential.
Discovery receives the connection ID as an opaque pacing key; providers pass it
to shared clients that implement per-connection pacing.

`ExternalPrincipal.connection_metadata` carries only bounded, non-secret
strings needed to identify a connection. The callback accepts at most 16
snake-case keys with values of at most 255 characters. It rejects credential
and authorization material before any connection row changes. Access and
refresh tokens remain in `external_credentials`.

The shared OAuth state lifecycle doesn't vary by provider. Every flow uses a
signed JSON Web Token (JWT), one server-side state row, expiry checks, and
single-use consumption. Providers use PKCE by default. A provider can declare
`pkce="none"` only when its documented authorization protocol doesn't support
PKCE; that exception doesn't change state validation.

Each provider package's `__init__.py` exports exactly one
`PROVIDER: IntegrationProviderPlugin`. The contract is intentionally
boring — data plus bounded callable contributions. Preview definitions
contain a kind, audit operation name, and raw-content fetch function; the
engine retains connection scoping, response bounds, HTML sanitization, and
failure auditing. The conversation route passes the matched context target to the
fetch, so a provider can route the read through that account. Successful preview renders are not audited: the governed
tool call that surfaced the content is the durable audit record, and
per-render read events add noise. File source definitions name an entity
kind, its scoped reference model, an audit operation name, and a bounded
`download` of original bytes. They let a person view or save a provider file
from a tool card without an agent turn; the engine keeps the role check, the
conversation's active context check, the Files write, and the audit. Anything
a provider needs
beyond this is a sign the engine is missing a seam; extend the engine,
don't grow the contract ad hoc. The optional metadata job kind lets a
warehouse-style provider trigger provider-owned cache refresh from discovery
and selection without an engine branch.

The optional table-scope adapter is the support signal for provider-neutral
row-filter management. Shared integration code owns persisted rules, management
services and routes, the dialect-parametric rewrite engine, and the operator
UI. A warehouse provider contributes column eligibility, SQL predicate and
parameter emission, reference exceptions, modifier validation, and enforcement
wiring in its query tool. BigQuery is the first adapter. A later warehouse
provider reuses the shared layers without adding provider branches to them.

### 4.3 The loader

`services/integrations/loader.py`:

```python
def load_enabled_providers() -> None:
    for key in settings.INTEGRATIONS_ENABLED_PROVIDERS:
        module = importlib.import_module(f"integrations.{key}")
        plugin = module.PROVIDER
        _validate(plugin, expected_key=key)   # see invariants below
        register_provider_manifest(plugin.manifest)
        for definition in plugin.tool_definitions:
            register_tool_definition(definition)
```

- Called by `assemble_runtime_catalogs()` after built-in job handlers, internal
  entity resolvers, and core runtime tools are registered. The API lifespan,
  worker supervisor and standalone runners, maintenance commands, live eval
  runner, and test bootstrap invoke this explicit, idempotent composition entry
  point, so every process gets the same catalogs. Assembly serializes callers;
  after one attempt fails, later calls re-raise that failure instead of using or
  extending partially registered process state.
- **Fail-fast at boot**: an unknown key (module missing), a package without
  `PROVIDER`, or a plugin failing validation raises at startup. A
  misconfigured deployment must not come up half-integrated.
- Import-time invariants (extending the manifest and registry checks):
  `manifest.provider_key == key == package name`; every tool's
  `provider == key`; every tool name starts with `f"{key}_"`; API-key mode
  requires form fields; `requires_discovery` requires
  `discover_resources`; and every tool carries a complete `ToolPresentation`
  (principle 2 is machine-checked, not aspirational). For OAuth providers, a
  protocol that sends `scope` requires declared scopes, while a protocol that
  omits `scope` forbids them. Provider-owned identity requires an access-token
  fetch function. Google userinfo identity forbids provider identity
  functions.
- A future _external_ distribution path (separately installed provider
  wheels discovered via an entry-point group) slots in behind the same
  contract: the loader gains a second source of `IntegrationProviderPlugin`
  values and nothing else changes. Not built until someone needs it.

### 4.4 Settings

- `INTEGRATIONS_ENABLED_PROVIDERS: list[str] = []` — the boot-time
  enablement list. Empty default: integrations are opt-in per deployment.
- Per-provider operational settings (OAuth client ids and secrets)
  live in provider-owned `BaseSettings` inside `integrations/PROVIDER_KEY/`.
  Provider configuration is deployment state, but keeping its schema in the
  package preserves the import boundary. These values are prerequisites for
  loading or using the provider, not a second enablement mechanism.

### 4.5 Optional dependencies

Per-provider extras in `apps/api/pyproject.toml` when (and only when) a
provider needs an SDK, following the storage precedent exactly: extra
`integration-PROVIDER_KEY`, guarded import inside the module
(`try: import x / except ImportError: x = None`), instantiation-time
failure with a clear error naming the extra. All shipped providers use REST
and declare no extra.

### 4.6 Import laws (enforced)

1. Nothing under `services/`, `routes/`, `models/`, `workers/`, or
   `core/` imports `integrations.*` — except `services/integrations/
loader.py` (dynamically, by configured key).
2. `integrations.PROVIDER_KEY` may import the published `services/integrations/`
   seams (plugin contract, `http.py` retries, credential accessors,
   domain vocabulary), `services/secrets/` ops,
   `services/agents/runtime/tools/` contract + decorator,
   `services/jobs/registry.py` solely to register a provider-owned handler,
   `services/files/contract.py` for the canonical file-type inventory and
   policy lookups,
   `core/exceptions/`, `core/settings`, and `utils/`. Nothing else in
   `services/` without adding the seam to this list first.
   The file-policy permission covers that exact module only. File storage,
   upload, revision, and other file-service operations remain private.
3. `integrations.PROVIDER_A` never imports `integrations.PROVIDER_B`.
4. Enforcement: a dedicated test (`tests/contract/test_integration_import_laws.py`)
   walks the AST of both trees and asserts 1–3. It runs in the default
   suite so violations fail CI, not review.

`services/integrations/files/` publishes workspace File source resolution,
bounded revision reads, and File-copy creation for integration tools. It owns
private File and storage access, reservation locking, filename handling, and
conversation linking. Providers retain their type and size policy, reviewed
pins, and operation audit evidence. The shared seam also exports the core
`FileReference` type. Providers do not import private File, storage, or entity
resolver modules directly.

Engine-owned vendor seams live under `services/integrations/` only when more
than one provider package needs the same transport behavior. The Microsoft
Graph seam owns global-cloud Entra authority validation, delegated identity,
typed Graph errors, per-connection pacing, immutable Outlook IDs, bounded
pagination and downloads, and connection credential resolution. It imports no
provider package. Outlook and SharePoint packages remain responsible for their
manifests, settings, discovery, operations, and tools.

The vendor MCP seam (`services/integrations/mcp/`) owns the JSON-RPC client
for vendor-hosted Model Context Protocol servers. It runs on the shared HTTP
seam's retries and request policy, in session mode (`2025-11-25`) or the
stateless `2026-07-28` mode. It owns tool pins, the live tool check, and
result parsing. A provider passes a fixed HTTPS URL, its token function, a connection
key, and its pins. It can add a response error mapper for the vendor's failure
bodies and a per-attempt context for pacing. Every call is checked against
the pins and the server's live tool list, which each process reads at most
hourly. A tool without a pin fails before the call with
`IntegrationToolUnavailableError`. So does a call the live tool no longer
takes: the tool is gone, an input the call sends was removed, a required input
is missing, or a read lost its read-only hint. Any other edit, such as a new
optional input, reply field, or description, is logged as "Provider MCP tools
changed since review" and the call runs. To clear the warning, review the
edit and update the pin's hashes. The client declares no client capabilities
and fails closed on any request from the server, except on a pin that sets
`accepts_confirmation` in stateless mode. Those calls declare form
elicitation, and a vendor's `input_required` form becomes a
`VendorConfirmationRequiredError`. The wrapper calls through
`with_vendor_confirmation`, which suspends the run like an approval and, on
resume, sends the saved arguments with the vendor's state and the person's
choice (see [agent runtime](agent-runtime.md#vendor-confirmations)).
Providers keep their manifests, scopes, pins, and wrappers. Wrapped tools stay
`code_eligible=False`.

The Google Workspace MCP seam (`services/integrations/google_workspace_mcp/`)
sits on the vendor MCP seam for providers that call Google's hosted servers.
`google_mcp_client` builds a client for `https://HOST/mcp/v1` in the stateless
mode, named `Praxis`, with Google's failure classifier as its response error
mapper. `call_google_tool` classifies `isError` results and names a
per-minute quota stop once the shared retries give up. The classifier turns
Google's replies into stable recovery codes (`mcp_service_disabled`,
`scope_missing`, `quota_daily`, `quota_minute`, `agent_client_required`, and
`restricted_by_policy`) with fix text. `check_google_connection` runs
`server/discover` and the product's cheapest read, keeps a healthy answer for
an hour per connection and a recovery code for five minutes, and returns the
code for discovery to record as a degraded reason. Each product package keeps its host, scopes, manifest, pins, and
tools.

### 4.7 Integration operation runtime

Provider tools contribute typed operations and safe evidence; the integration
service owns the repeated lifecycle:

- `context/fan_out.py::run_context_fan_out` selects every compatible active
  resource, while `context/targeted.py::run_context_targets` groups exact
  scoped references. Both delegate authorization, denial evidence, exception
  isolation, sanitization, and result construction to one private execution
  loop.
- `context/results.py` publishes `IntegrationFanOutEntry`,
  `IntegrationFanOutOutput`, and `serialize_fan_out_results`. Provider result
  models subclass those bases only to narrow `data` or `results`; they never
  copy the outer fields or add another serializer.
  `split_fan_out_tool_return` in the same module is the sole owner of the
  model/transcript projection. Tools import it directly to project the fixed
  `model_result` and `display_result` keys into the tool return and its
  `public_result` metadata. Both projections preserve envelope order and error
  status, including retained unverified evidence, without publishing internal
  authorization fields. Non-mapping data passes through unchanged.
- `services/integrations/operations.py` publishes
  `IntegrationAuditOutcome` and `run_audited_integration_operation`. The
  runner resolves the registered tool definition, validates the provider and
  binding against the actually dispatched tool, and derives external-write
  durability from effect/egress metadata. Caller-supplied tool names or context
  bindings that disagree with the dispatched definition fail before provider
  execution.
  An external write must supply bounded pending `IntegrationOperationDetail`;
  the runner commits it before provider execution and correlates strict
  terminal evidence. Outcomes accept terminal statuses only; reads remain
  best-effort.
  Every provider request also supplies the shared HTTP seam with one semantic
  policy: `read`, `idempotent_write`, or `mutation`. The policy is mandatory at
  the call site; neither an HTTP verb nor an operation-name string implies
  retry safety. Reads retain bounded retry behavior. `idempotent_write` is
  reserved for provider-documented and tested idempotency mechanisms. A
  `mutation` request is attempted once for timeout, connection, rate-limit, and
  server-failure paths; a received 401 may trigger exactly one credential
  refresh and new attempt because the rejection proves the mutation did not
  run.

  Failed requests carry a typed `not_dispatched`, `rejected`, or `ambiguous`
  disposition into the operation runner. The runner records provable
  non-dispatch/rejection as ordinary failure and ambiguity as
  `unverified_mutation`. Unknown mutation exceptions are conservative:
  cancellation or a lost/malformed response after transport begins is
  ambiguous. Cancellation before the transport call remains non-dispatched;
  cancellation during a request uses a bounded shielded terminal-audit
  finalizer and then propagates. No ambiguous mutation is automatically
  replayed.

A normal operation function resolves its provider client, executes one
provider operation, and returns one typed terminal projection:

```python
async def operation(entry: ResolvedContextEntry):
    async def execute():
        result = await provider_operation(...)
        return IntegrationAuditOutcome(
            result,
            external_ref=result.get("id"),
        )

    return await run_audited_integration_operation(
        ctx,
        entry,
        tool_name="provider_operation",
        operation="operation",
        execute=execute,
        # Required for registered external writes; omit for reads.
        pending_operation_detail=pending_detail(entry),
    )

results = await run_context_fan_out(ctx, binding=BINDING, operation=operation)
return {"results": serialize_fan_out_results(results)}
```

The provider must not choose audit durability, add a write-denial callback,
wrap the shared audit recorder, or recreate the outer envelope. A legitimate
one-provider-request/many-context topology may keep a narrowly named adapter,
as BigQuery does with `run_multi_context_query_with_audit`, but persistence
still delegates to the shared runner.

### 4.8 Graceful degradation

Disabling a provider must degrade agents, not brick them. Two engine
behaviors guarantee this:

- **Write-time stays strict**: saving an agent with a tool name absent
  from the live catalog is still rejected (`normalize_tool_configuration`).
- **Run-time goes lenient for absences**: `build_runtime_tools` skips a
  saved `tool_names` entry that is missing from the catalog — logging a
  warning and recording the skipped names in run metadata — instead of
  raising `ModelConfigurationError`. An agent that had Gmail tools keeps
  running (without them) when Gmail is disabled; the tool selector
  renders unavailable saved tools, so the UI story is consistent.
  Unknown _policies_ and other config corruption still raise — leniency
  applies only to catalog absence.

## 5. Frontend layout

### 5.1 Single frontend package

`apps/web` stays a single Vite SPA. A pnpm workspace with
`packages/integration-*` adds build orchestration, dependency checks, Knip
configuration, and version management. It provides no runtime separation
because every package enters the same bundle. Directory rules, dependency
checks, and per-provider lazy chunks enforce boundaries and keep unavailable
provider UI out of the browser. Revisit this decision if provider UI becomes
separately distributed or installed.

### 5.2 The module namespace

```
apps/web/src/integrations/
  contract.ts        # IntegrationUiModule type and re-exported tool-UI contracts
  registry.ts        # providerKey maps to a lazy provider import
  provider-ui.tsx    # IntegrationProviderUi identity and the shared tool heading
  read-presenter.tsx # fan-out and single-result read presenter factories
  write-presenter.tsx# approval, lifecycle, and settled fan-out for writes
  write-copy.ts      # lifecycle sentence templates shared by every provider
  tool-details.ts    # argument readers and details-popover builders
  connect-help.tsx   # setup guidance cards
  gmail/
    index.ts         # default-exports IntegrationUiModule
    provider.ts      # the provider's IntegrationProviderUi object
    presenters/      # one ToolRowPresenter per tool, built on the seams
    components/      # provider visuals, including the logo
    lib/             # parsers and detail builders
    api/             # TanStack Query operations, when needed
  google_ads/
  ...
```

Root files are the shared seams. The dependency rules forbid one provider
directory importing another, so anything two providers need lives at the root
or in the engine-owned `src/components/tool-ui/` kits.

`src/integrations/` sits beside `src/features/` — same reasoning as the
backend: a boundary, not a subfolder.

### 5.3 The module contract

```ts
export type IntegrationUiModule = {
  catalogDescription?: string;
  credentialLabel?: string; // defaults to "API key"
  ConnectHelp?: ComponentType<{ provider: IntegrationProvider }>;
  Logo: ComponentType<SVGProps<SVGSVGElement>>; // also the tool-ui icon token equal to the provider key
  providerKey: string;
  toolIcons?: Record<string, ComponentType<SVGProps<SVGSVGElement>>>; // other icon tokens, such as one product of a suite
  toolRowPresenters?: ToolRowPresenter[]; // custom rows, first-match-wins
};
```

A presenter can also set `renderVendorSummary(activity)`. When a vendor asks
the person to confirm a call, the shared confirmation card draws that summary
in place of its plain field list.

- `registry.ts` holds a static `Record<string, () => Promise<{default:
IntegrationUiModule}>>`. Static import literals are required for Vite to
  code-split — one chunk per provider, fetched only when needed.
- Load triggers: the integrations page loads modules for the provider keys
  the server catalog returns; the conversation view loads modules for the
  distinct provider keys present in rendered tool activities
  (`ToolPresentationEntry.provider` already flows to the client).
- **Progressive enhancement**: until a module resolves (or when a provider
  ships none), the declarative default row renders from the server-declared
  presentation. A missing/slow/broken provider chunk can never block a
  conversation from rendering.

### 5.4 Dispatch integration

Core presenter families contribute self-contained presenters from sibling
feature modules. `renderCustomToolCallRow` preserves their explicit order,
then consults loaded integration modules keyed by the activity's provider.
The tool-UI icon resolver checks module-contributed icons before the built-in
token map. No other shared file changes per provider.

### 5.5 Boundary rules (enforced in `.dependency-cruiser.cjs`)

1. `^src/integrations` may import only `^src/components/ui`,
   `^src/components/tool-ui`, `^src/lib`, and
   `^src/integrations/contract` — never `app/`, `routes/`, `features/`,
   `config/`. The engine-owned `^src/components/tool-ui` presenter kits may
   import only shared UI primitives, framework-light `lib` helpers, and
   sibling kit modules; they never reach back into features or providers.
2. `^src/(features|routes|app)` may import from `^src/integrations` only
   via `^src/integrations/(registry|contract)`.
3. No provider dir imports a sibling provider dir.
4. The tool-UI contract types a provider needs (`ToolActivity`,
   `ToolRowPresenter`/`ToolRowPresenterProps`, `ToolUi`) are published
   type-only through `src/integrations/contract.ts` (re-exporting from
   their defining modules) so rule 1 stays a clean path rule. Knip treats
   `src/integrations/*/index.ts` as entry points.

## 6. Provider enablement, end to end

| Layer              | Mechanism                                                         | Effect when off                                                                  |
| ------------------ | ----------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| Install (backend)  | pyproject extra `integration-PROVIDER_KEY`                        | SDK absent; package import-guards explain which extra to install                 |
| Boot (backend)     | `INTEGRATIONS_ENABLED_PROVIDERS`                                  | package never imported: no manifest, no tools, no catalog/provider-card presence |
| Boot (frontend)    | server catalog is the source of truth                             | provider card absent; module chunk never requested                               |
| Workspace (future) | per-workspace provider toggles on the same `is_tool_allowed` seam | provider hidden for that workspace                                               |

## 7. Failure modes and countermeasures

| Failure mode                                | Countermeasure here                                                                                |
| ------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| Everything shipped always                   | boot-time enablement list; lazy web chunks; per-provider extras                                    |
| Provider logic woven through shared modules | package namespaces + machine-enforced import laws (§4.6, §5.5)                                     |
| Every tool needed bespoke UI                | default-first: server-declared presentation renders everything; custom rows exceptional            |
| One provider's change regression-tested all | per-package tests; provider→provider imports forbidden                                             |
| Registry sprawl                             | single registry retained; contribution via one boring contract; loader invariants machine-check it |
| Disabling anything broke agents             | lenient run-time resolution (§4.8); UI preserves unavailable saved tools                           |

## 8. Provider addition checklist

Adding a provider touches:

1. `apps/api/integrations/PROVIDER_KEY/` — the package (manifest, client,
   discovery, operations, a one-module-per-tool tree with presentations,
   per-package tests).
2. `apps/api/pyproject.toml` — an extra, only if it needs an SDK.
3. Provider-owned `BaseSettings` in the package for operational values such
   as client ids and tokens, only if OAuth/config-gated.
4. Optionally contribute preview definitions from the provider package;
   do not add provider routes or branches to shared services.
5. If the provider owns a metadata cache, register its handler through
   `services/jobs/registry.py` and declare only the kind on the plugin.
6. Optionally add `apps/web/src/integrations/PROVIDER_KEY/` and **one line** in
   `src/integrations/registry.ts` — only if it earns custom UI. Add a semantic
   token to the closed `VALID_TOOL_ICONS` set when its tool presentations need
   a provider icon.
7. Determine whether a tool returns content a person wants to **see** rather
   than read about. If so, name the engine-owned presenter kits and optional
   preview kinds the provider package composes; provider packages contribute
   adapters only and never add kit logic.
8. Governance §2 policy review: writes default `approval`; spend ops
   `supports_auto=False`. No exceptions by packaging.
9. Build each normal tool over the §4.7 context, audit-outcome, and result
   seams. External writes supply bounded pending intent; providers do not own
   denial callbacks, durability switches, audit runners, or outer serializers.
10. Declare `IntegrationRequestPolicy` on every provider-client call. Query
    POSTs are reads; external writes are mutations unless a real provider
    idempotency mechanism is documented and covered.
11. Declare `identity_source` on the OAuth protocol. Provider-owned identity
    also declares the token-response extractor when available and the required
    access-token fetch function. Set the manifest's `oauth_account_name` to
    the account people sign in with (`"Microsoft"` gives **Sign In With
    Microsoft**); registration rejects an OAuth provider without it.
12. Declare remote token revocation explicitly. Use `revoke_token="none"` only
    when the authorization server has no revocation endpoint or when a
    revocation would end grants that other connections share. Set the
    manifest's `oauth_access_url` to the page where people remove the grant
    themselves, so the **Disconnect** dialog can link to it.
13. When granted scopes carry a resource prefix or use provider-specific case,
    declare `scope_resource_prefix` and cover normalized callback storage.
14. If token failures have documented recovery classes, declare
    `classify_token_error` and test both classified and unclassified failures.
15. If two or more packages share one vendor transport, put the vendor seam in
    `services/integrations/`; keep manifests, settings, discovery, operations,
    and tools in each provider package.
16. Extend test-only provider enumeration fixtures; these are coverage seams,
    not runtime registration.

It must NOT touch: the registry/dispatch internals, the manifest module,
the loader, the SSE protocol, the presentation schema, another provider,
or any `features/` code. Reviewers hold the line here.

The Meta Ads foundation has one explicit exception: a provider-neutral
`credentialLabel` field on `IntegrationUiModule`, resolved through the registry.
The six existing integration feature call sites are `add-account-button.tsx`,
`api-key-connect-dialog.tsx`, `api-key-connect-form-model.ts`,
`connection-row.tsx`, `connection-status.ts`, and `connection-status-badge.tsx`.
They use the same label for connection, replacement, and recovery copy. Meta Ads
sets **Access token**, iCloud Mail and iCloud Calendar **App-specific
password**; other providers retain **API key**. This exception adds
no provider branch or backend contract change.

## 9. Provider set

Every provider with write tools configures `src/integrations/write-presenter.tsx`
directly with its `IntegrationProviderUi` object and a copy spec. This
provider-neutral seam owns approval argument merging, fail-closed validation,
untrusted-source metadata, lifecycle states, lifecycle copy, and settled
fan-out rendering. Provider packages own parsers, validation, prompts,
summaries, and outcome components.
Search Console and Outlook Mail supply `renderUnverifiedOutcome` to retain
detailed evidence beneath the warning. Google Ads keeps its failure view without
that callback. The shared module imports no provider package, and providers
import no sibling.

Editable budget assignments refresh display evidence through the authorized
conversation-scoped entity lookup. Campaign reads establish source budget IDs;
budget reads provide verified source and destination details. The shared
approval refresh query keys results by workspace, conversation, tool, and
selection. Approval remains unavailable while evidence loads or fails, and
late responses cannot replace another selection. Refreshes update display
evidence without changing the operator's decision or executable edits.

The shipped providers are Gmail, Google Ads, Airtable, BigQuery, Google
Analytics, iCloud Mail, iCloud Calendar, Meta Ads, Notion, Outlook Mail,
Outlook Calendar, SharePoint, and Microsoft Teams.
Each follows the section 8 checklist. There is no sample provider in product
code: contract and loader tests use a suite-local test provider registered
through the loader in test code — fixtures under the test tree — with provider
HTTP (token/userinfo/discovery endpoints) mocked at the transport layer.
Manual quality assurance uses real development credentials. Airtable's API key
provides a convenient connection test. OAuth providers use the engine's generic
manifest-driven OAuth flow; pasted credentials use the shared API-key
connection path.

Meta Ads contributes workspace-owned System User token connections and bounded
ad account discovery over its own asynchronous Graph client. It uses optional
deployment app-secret proof and discovers writability from token permissions,
account tasks, and active account status. Its web module supplies setup help,
the Meta logo, and the credential label above. `meta_ads_run_insights`,
`meta_ads_get_accounts`, `meta_ads_list_objects`,
`meta_ads_get_object_details`, `meta_ads_list_conversions`,
`meta_ads_list_activities`, `meta_ads_check_delivery`, and
`meta_ads_list_recommendations` contribute bounded read tools and presenters
through the shared fan-out and audit seams. Insights, objects, conversions,
and change history use retained results. Insights resolves custom conversion
names within each account's report budget and names custom events from their
action types. `meta_ads_list_assets` lists Pages, Instagram accounts, media,
posts, pixels, apps, and audiences as scoped references, and Meta's suggested
EU advertiser names as text. Post text returns as untrusted-content nodes.
`meta_ads_search_targeting` and `meta_ads_estimate_audience` read targeting
keys and audience estimates, with an audience resolver for the draft's
audiences. Approval-gated `meta_ads_update_status`, `meta_ads_update_budgets`,
`meta_ads_schedule_budget_increases`, `meta_ads_update_campaigns`,
`meta_ads_update_ad_sets`, `meta_ads_update_targeting`, `meta_ads_update_ads`,
`meta_ads_upload_media`, `meta_ads_create_campaign`, `meta_ads_create_ad_set`,
`meta_ads_create_ads`, `meta_ads_copy_ads`, and `meta_ads_launch_campaign`
write through the shared write presenter and the provider's mutation ledger.
Campaigns and ad sets are created paused unless the approved card says active,
and a launch always creates them paused. Targeting edits take
additions and removals, never a whole spec: Meta replaces the spec on update,
so the tool writes back only the changed sections and keeps every key Praxis
doesn't model, so a placement change leaves who the ad set reaches exactly as
read. Ad creation edits its nested ads through a `structured` approval field
and adds Page, Instagram account, media, and post resolvers. Ad set creation
adds pixel and app resolvers and edits its budget and targeting through
`structured` fields. Campaign creation takes its account from the one writable
selected account and edits its budget through a `structured` field. Launching
composes the three create operations in one audited operation with one ledger:
it builds a new campaign with its ad sets and ads in one approval and turns on
the ad sets, then the campaign, only when everything was built and confirmed.
OAuth and event delivery remain pending. Live agency qualification remains
unverified after the maintainer accepted its assumptions for implementation.

Outlook Mail, Outlook Calendar, SharePoint, and Microsoft Teams share the
engine-owned Microsoft Graph seam. Each provider has an isolated Entra
application, settings, manifest, discovery implementation, and lazy web module.
These foundation packages expose connections and resources. Microsoft Teams
connects one read-only `teams_account` resource with delegated meeting,
transcript, and attendance permissions. It contributes four automatic read
tools that list Teams meetings, read one occurrence's transcript in windows,
find text in it, and get who attended, with a `teams_meeting` resolver.
Outlook Mail contributes six
bounded read tools, a tool that saves an attachment to Files, scoped message
and attachment resolvers, an `outlook_message` preview, and an
`outlook_attachment` file source. Outlook Mail supplies a `ReadOnlyResourceLookup`
and a `ResourceLookup` form for shared mailboxes that Graph cannot enumerate.
The selection service verifies the address through the provider before it
persists a read-only resource. Discovery leaves that resource type alone.
Seven approval-gated mail writes require one selected personal mailbox and
retain immutable message references and terminal evidence. Move and update also
support operator-configured automatic execution. Real-tenant
reply rendering verification remains pending. SharePoint contributes bounded
folder listing, drive-root search, and exact-ID reference resolution within
selected libraries. The listing tool's optional `folder` entity field exposes
authorised name and exact lookup through the conversation-scoped API.
The resolver returns up to 25 file and folder choices with kind descriptions;
exact lookup accepts at most 25 values. An editable browser picker is pending.
Listing and search exclude packages, remote shortcuts, and foreign-drive items.
The folder and search presenters use the shared fan-out read seam and DataTable
with validated public item fields. Search echoes the query and shows per-library
counts, including zero matches. Both retain partial failures and fall back to
the default row for malformed results.
SharePoint file reads target one selected library, download at most 50 MiB by
default, and return at most 64 KiB of Markdown per UTF-8 byte window with a
citation and typed provenance. Windows and case-insensitive literal find cover
the whole converted document. Find returns at most 25 excerpts with byte offsets
that the read tool accepts. Conversion, windowing, and matching run inside the
30-second cancellable worker; only bounded responses leave it. Each call is a
fresh audited download and conversion. The shared UTF-8 window helper also
serves native file reads. Bulk conversion retains its separate 2 MiB default
output cap, which Knowledge Base import overrides with its document limit. The shared Graph client
excludes signed download URLs from results and HTTP diagnostics. The shared converter supports cancellable process
execution with a deadline and strict UTF-8 decoding, used by SharePoint.
Its result entry point supplies actual truncation state and conversion source
to SharePoint and Outlook attachment reads; existing string callers retain
replacement decoding. Other conversion callers retain thread execution.
The file-content presenter uses the shared read seam and Markdown renderer with
guarded citations, size and type details, and an explicit truncation badge.
Window positions use formatted sizes, with separate badges for remaining
content and retained conversion limits. Find results show escaped excerpts,
literal query emphasis, match counts, and guarded citations without raw offsets
or a fixed search-cap notice. The shared read seam passes raw tool arguments
to its result renderer for provider-validated query emphasis. This shared edit
extends the published presenter contract without adding provider branches or
changing existing renderers.
SharePoint link resolution returns a scoped reference from a direct library
path or the Graph sharing endpoint. It makes at most one logical request per
selected connection, checks the resolved drive against that connection's
selected libraries, and retains untrusted provenance for item metadata and
library-selection recovery hints. It uses the shared context and audit runners.
The link presenter reuses the shared item table and read seam. The seam's
optional failure renderer shows escaped site/library recovery hints alongside
the error message. Pasted URLs remain plain text, and only validated result
citations become links.
Outlook Calendar contributes five bounded read tools on selected calendars:
event listing and reading fan out, while availability, meeting-time
suggestions, and people search run once per connection. Four writes create,
update, respond to, and cancel events. Each targets one calendar and needs
approval on every call, because invitations and cancellations reach other
people. Times are wall-clock values with a named zone, and a write sends the
calendar and zone the approver saw. Scoped calendar and event resolvers back
the approval pickers. The cards use the provider-neutral calendar kit in
`components/tool-ui/calendar/`.
Gmail and Outlook share the provider-neutral preview query and content loader
in `components/tool-ui/`; provider wrappers own metadata
chips and message presentation.

Outlook and SharePoint retain per-tool preparation closures and use the
provider-neutral `services/integrations/write_lifecycle.py` for prepared
execution, cancellation, and outcome callbacks. The audit runner remains the
only owner of pending and terminal persistence. The lifecycle helper imports
no provider and branches on no provider key; each package owns its state and
outcome evidence.

SharePoint contributes three approval-gated external writes: folder creation,
file creation from text or workspace Files, and version-pinned replacement. Discovery requires
both delegated write scopes before marking drives writable. Upload sessions
use public-address pinning without bearer tokens or diagnostic URLs. Byte counts
and QuickXorHash verify commits; uncertain outcomes are retained without
replay. Read results expose the opaque version needed for replacement.
Three write presenters cover folders, text content, and workspace File sources.
The File picker requires explicit server-retained review of a changed selection
before approval. Execution retains the reviewed revision and hash. Copies create
immutable workspace Files through a read binding; their presenter uses the
shared read-result seam, which also supports settled internal writes. Its source
citation uses the shared URL guard and its saved File link uses a validated ID.
The module registers nine presenters.

The loader permits an integration argument field to use the registered,
core-owned `file` resolver. Every other entity kind retains the provider-owned
resolver requirement. The runtime tool contract permits `provider_query`
egress for an internal write only with a read-only integration binding.
These shared changes support File imports without provider-specific branches
or external-write permission changes.

BigQuery demonstrates the checklist end to end. Its package under
`integrations/bigquery/` contributes a workspace-owned service-account
manifest, a bounded REST client, dataset discovery, a schema-cache metadata
sync job declared through the plugin's job kind and registered via the narrow
jobs-registry seam (§4.6), and three read tools: cache-backed table listing
and schema lookup plus a dry-run-gated SELECT query bounded by active
datasets, reference count, bytes, rows, and location. It needs no SDK extra,
provider-specific engine branch, or registration edit. The shared Google
service-account helper receives the provider key from each caller so
validation and token errors stay correctly attributed without coupling the
credential layer to any one Google provider. Warehouse values remain plain
typed data under the operator-controlled database exception recorded in the
threat model. Its lazy frontend module supplies a BigQuery icon,
plain-language connection guidance, and guarded table, schema, and query
presenters; the shared service-account form stays manifest-driven and
write-only.

Google Analytics demonstrates the OAuth-plus-service-account variant. Its
workspace-owned package uses its own Google Cloud OAuth client, requests only
`analytics.readonly`, and discovers selectable GA4 properties from paged Admin
API account summaries without per-property enrichment calls. Accounts remain
display metadata rather than selectable resources. Its Data/Admin REST client
uses bearer authorization, explicit read policies, bounded pagination, and the
shared refresh-once credential seam. The lazy frontend module contributes the
provider mark and setup guidance. Its five code-eligible read tools list bounded
standard/custom report fields, check which candidate fields can be added to a
compatible standard report per property, and run structured standard or
realtime GA4 reports with typed metric values and the shared report row bound.
They also expose each property's bounded Admin API Google Ads link list without
creator email addresses so an agent can verify the provider-native bridge before
comparing reports. Standard reports also surface access-restriction and sampling
metadata.

Google Search Console uses workspace-owned OAuth with an isolated Google Cloud
OAuth client and the full `webmasters` scope. Its bearer-only REST client
canonicalizes the site URL scheme and host while retaining the provider path,
then URL-encodes the identifier in request paths. One `sites.list`
request discovers verified domain and URL-prefix properties. Permission levels
make owner resources writable while full-user and restricted-user resources
remain read-only. The lazy frontend module supplies the provider mark and setup
guidance. Three code-eligible read tools return bounded, typed Search Analytics
rows, submitted sitemap status, and indexed-status inspections for requested
URLs. URL Inspection routes each URL to the most specific selected URL-prefix
property, falling back to a matching domain property, and caps each call at ten
URLs. Query and page values, sitemap paths, canonicals, referring URLs, and
provider error text carry untrusted-content provenance. The lazy presenters
compose the shared fan-out and table kits. One code-eligible write tool submits
or resubmits up to 20 sitemap URLs against the selected writable properties.
It defaults to approval, supports scheduled automatic execution, declares each
provider request as a non-retried mutation, and records pending intent before
dispatch. A read after each write records the submitted sitemap's processing
state as terminal evidence; ambiguous transport outcomes remain unverified.
Its presenter configures the shared integration write renderer and supplies
provider-owned summary and outcome tables. It explains that Google decides
whether and when to crawl the URLs.
An operator setting adds the `indexing` OAuth scope and exposes a second write
tool for Indexing API notifications. The tool accepts only declared job posting
or livestream video page types, verifies Search Console Owner permission before
approval, and sends no more than 20 sequential notifications. It never supports
automatic execution. Each confirmed publish is followed by a metadata read,
while ambiguous transport outcomes remain unverified. The presenter states
Google's eligibility restriction and doesn't promise a crawl or indexing result.

Notion demonstrates a user-owned public OAuth integration whose provider
protocol differs from Google's. It omits scopes and PKCE, uses HTTP Basic
authentication with JSON token bodies, resolves the personal grant from the
token response or the authenticated bot endpoint, and sends the pinned Notion
API version on every request. Its package discovers one stable
`notion_workspace` resource for the grant. The authorization picker controls
page access; discovery doesn't claim to enumerate those pages. Three bounded
read tools search titles, read enhanced Markdown, and query data-source records.
Search continuation cursors are opaque and bind subsequent requests to the
active Notion workspace that issued them. Process-local connection pacing
complements the shared provider retry policy. Each queried record caps its
compact property payload at 24 KiB and reports whether properties were omitted.
The complete serialized output of every Notion tool is capped at 768 KiB; an
oversized result asks the model to retry with a lower result count. The lazy
frontend module contributes the provider mark, connection guidance, and
read-result presenters.

iCloud Mail is the first personal pasted-secret provider: each person connects
their own mailbox with an address and an app-specific password, because Apple
offers no OAuth scope for iCloud Mail. It speaks IMAP, not HTTP, so its package
owns a small `imaplib` client against a fixed Apple host instead of using the
shared HTTP seam, and runs each short session off the event loop. The client's
only command surface opens folders with `EXAMINE` and fetches with
`BODY.PEEK`, so reads can't mark mail as read. Two narrower session types hold the
only writes: one files a copy of a sent email in the Sent folder, and one,
which only the draft tools get, appends to the Drafts folder and removes one
replaced draft from it. When Apple refuses the password
during a tool call, the package calls the provider-neutral
`mark_credential_rejected` so the connection asks for a new one. Its three read
tools reuse the shared message kit and preview route. See the
[iCloud Mail reference](../implementation/integrations/icloud-mail.md).

iCloud Calendar uses the same personal pasted-secret flow and the shared
`resolve_personal_password` helper. CalDAV is HTTP, so its client sends
`PROPFIND` and `REPORT` through the shared HTTP seam and follows hrefs only on
iCloud hosts. It expands recurring events locally with `icalendar` and
`dateutil` rather than a CalDAV library, which would bring its own HTTP stack.
Its two read tools reuse the shared calendar kit. See the
[iCloud Calendar reference](../implementation/integrations/icloud-calendar.md).
