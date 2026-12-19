# Agent runtime architecture

Status: **implemented end to end**. The backend includes the model registry,
`agent_runs`, the Pydantic AI runtime core, event sinks, durable streamed
interactive turns, scheduled-run worker execution, approval suspend/resume, and
runtime delegation tools for approved specialist agents. The Vite app includes
typed conversation transport, a real chat surface, agent management, approval
controls, and delegated tool-call rendering. This note describes the runtime
and the design rules that preserve its structure.

## Decision

Run the agent runtime **in the Python API**. The frontend is a Vite single-page
application (SPA) that communicates only with FastAPI. It uses REST for data
and authentication, and a custom server-sent events (SSE) protocol for live
agent turns. The system doesn't use the Vercel AI SDK or its UI message format.
Praxis owns the execution loop and wire format.

Keeping the runtime in the API avoids a separate server-side JavaScript tier.
One backend owns runtime execution, providers, scheduling, authentication, and
audit. Scheduled execution therefore uses an in-process function call instead
of an HTTP call between services.

## Process topology

Three long-lived processes use one database:

| Process           | Role                                                             |
| ----------------- | ---------------------------------------------------------------- |
| `api` (FastAPI)   | REST and SSE turn or resume endpoints. Hosts interactive runs.   |
| `worker` (Python) | Claims due schedule runs and executes them via the same runtime. |
| `web` (Vite SPA)  | Static assets. No server runtime. Consumes the API.              |

The **`agent_schedule_runs` table is the only interface between scheduling and
execution handoff.** The scanner writes claimable rows; the worker pulls them.
Nothing calls an executor over HTTP. (`claim_due_schedule_runs` in
`services/agent_schedules/runs.py` implements the claim half with
`FOR UPDATE SKIP LOCKED`.)

A schedule run moves through the states in
`services/agent_schedules/domain.py` (`ALLOWED_SCHEDULE_RUN_TRANSITIONS`):

| From | To |
| --- | --- |
| `pending`, `retryable_failed` | `claimed`, `terminal_failed` |
| `claimed` | `claimed` (claim expired), `running`, `retryable_failed`, `terminal_failed` |
| `running` | `awaiting_approval`, `completed`, `cancelled`, `terminal_failed`, `retryable_failed` (agent run gone) |
| `awaiting_approval` | `completed`, `cancelled`, `terminal_failed` |

`completed`, `terminal_failed` and `cancelled` are final. Every status change
goes through `transition_schedule_run`, which refreshes the row under its lock
and raises `ConflictError` for any other change. Writers lock the schedule
first, then the run (`lock_schedule_and_run`), the same order the claim uses,
so two writers can't deadlock.

The schedule run mirrors its agent run. A failed agent run ends the schedule
run as `terminal_failed` and pauses the schedule. A cancelled agent run (the
person pressed Stop) ends it as `cancelled` and the schedule keeps its next
fire time, because stopping one run isn't pausing the schedule. Completion
and cancellation only set `next_run_at` while the schedule is active, so a
schedule paused mid-run stays paused. Pause, enable and run-now lock the
schedule row, and run-now refuses with a conflict while a run is `claimed`,
`running` or `awaiting_approval`, so one schedule never has two runs at once.

The worker process is wired into local Compose and `make dev` through
`workers.main`, which supervises the scheduled-agent runner and the generic
jobs runner. It shares the API image, database, provider settings, and storage
mount so scheduled runs use the same execution path as interactive turns.

## The single execution path

Interactive, scheduled, resumed, and delegated execution converge on one
coroutine:

```python
# services/agents/runtime/execute_run.py
async def execute_run(
    db,
    *,
    conversation_id,
    run_id,
    user_prompt,
    sink: EventSink | None = None,
    message_history=None,
    deferred_tool_results=None,
    usage=None,
) -> ExecuteRunResult:
    """Drive one agent turn to completion or approval suspension.

    Persists ConversationMessages and run lifecycle state independent of the sink.
    Emits live events to `sink` for streaming; scheduled runs pass a NullSink.
    """
```

- **Interactive turn:** the conversation route creates a pending `agent_run`,
  spawns a detached turn worker with its own database session and lease heartbeat,
  and drains a `StreamSink` to the HTTP response.
- **Scheduled turn:** the worker claims a run, opens (or reuses) the run's
  `conversation_id`, and calls `execute_run` with a `NullSink`, awaiting completion.
- **Approval resume:** `POST /agent-runs/{id}/resume` rebuilds the suspended
  message history from stored messages, loads the deferred tool requests, then
  re-enters `execute_run`.
- **Delegated child run:** `delegate_to_agent` creates an `agent_call`
  conversation and delegated child `agent_run`, then calls `execute_run` with an
  isolated session and shared usage accounting.

Persistence is inside `execute_run`, so a scheduled run without a live client
produces the same `ConversationMessage` history that someone can open later. Successful
runs commit final messages, usage, and terminal status at completion; failures
commit terminal run state before re-raising. The sink is **only** for live
streaming. It distributes events but is never the source of truth.

### Conversation ownership and delegation

A live conversation has one primary agent. The UI must not expose a
per-message agent selector in the composer. Such a selector makes thread
ownership, tool availability, and earlier assistant messages ambiguous.

Use `conversations.active_agent_id` as the canonical primary agent for the thread.
Users choose an agent when creating a conversation, or change the conversation's
primary agent through an explicit conversation setting outside the live turn flow.
`POST /conversations/{id}/turns` uses that primary agent; it does not accept an
arbitrary `agent_id` for each message.

Specialist agents are reached through Pydantic AI multi-agent delegation, not by
turning the chat into a multi-speaker selector. The primary agent receives
delegation tools for its `allowed_agent_ids`. The built-in agent has no
allowlist and may delegate to every other active agent in its workspace.
`list_delegate_agents` returns at most 100 agents per call and takes a search
term, so later agents stay reachable; approval pickers search and resolve
through the same visibility predicate. A delegate agent can run internally
and return a result to the primary agent, which remains responsible for the
user-visible response.

Persist delegation as run and subrun metadata. Stream it as tool activity when
useful. By default, `ConversationMessage` contains the visible primary
agent response, while delegate transcripts/results remain available for audit,
debugging, and future replay without cluttering the main conversation.
Delegated child conversations use `source="agent_call"` and are excluded from the
default conversation list; callers can still fetch them directly by id from run
metadata or a delegation tool-result link.

### Sub-agents

An agent with `subagents_enabled` (on for the built-in agent, off by default
for custom agents) gets the eager `run_subagent(role, instructions, task,
model_tier)` tool. It hands one token-heavy task to a throwaway sub-agent and
returns only its bounded result, so large reads and broad searches stay out of
the parent's context. `delegate_to_agent` and `run_subagent` share
`delegation/child_run.py`: a hidden delegated child conversation and run, a
`NullSink`, shared usage and limits, the parent's side-effect envelope, depth
checks, and approval bubbling. Depth is one level by schema as well as by
setting, and a child that raises is settled as failed before the parent sees
the result. Child approvals show the role, and the tool row
links to the child transcript.

No agent row is created. The child run's `agent_id` is the parent, and
`metadata_json["subagent"]` stores the role, instructions, and resolved model.
`load_run_context` rebuilds a transient, unsaved `Agent` from the live parent
row and that spec on every execution, so an approval resume uses the same
sub-agent and model, and anything the parent has lost since spawning is lost
too. Resume also re-checks that the parent still has sub-agents enabled and
that the saved model ranks no higher than the parent's current effective
model; otherwise the child fails closed and the parent recovers. The parent's
live model settings apply only when the sub-agent's model equals the parent's
effective model, including one inherited from the workspace default.

A sub-agent has the parent's tool selection and policies, never more. The
runtime removes delegation, `run_subagent`, and memory writes; it keeps
memory search. Memories recalled for the parent's turn reach a sub-agent only
through the instructions the parent writes. A `model_tier` picks the newest
active model of that tier from the parent's provider; without one, it uses the
workspace default model. A result above the parent's tier, or no match, uses
the parent's model, and Azure parents always keep their deployment.
Sub-agents run one at a time under the sequential tool mode.

### Run identity

The generic `agent_runs` table (`models/agent_run.py`) is the universal run
identity for both interactive and scheduled turns. `agent_schedule_runs`
requires `schedule_id` and `scheduled_for`, so it cannot be that identity; it is
the scheduler claim table and links to `agent_runs` once a worker starts
execution.

`agent_runs` keeps approval, resume, errors, usage, audit correlation, and stream
replay under one durable execution identifier, with `trigger` distinguishing
interactive from scheduled runs and hot usage columns alongside the full
`usage_json`.

### Streaming session ownership

Do not run `execute_run` on the request-scoped SQLAlchemy session after returning
the `StreamingResponse`. The request middleware commits or rolls back the
request session once the response object is produced, while the stream body may
still be executing.

The SSE endpoint can use either of these session ownership models:

- run the agent inside the streaming generator and own the session until the
  generator exits, or
- create a background task that opens its own database session and communicates
  with the stream through `StreamSink`.

In both cases, persistence must be abort-safe: user message, assistant deltas,
tool calls, terminal errors, and approval suspension state must commit at clear
boundaries rather than waiting for a long stream to finish.

Interactive turns return the runtime database transaction before each model
request and provider-backed helper call. Successful tools commit at the dispatch
boundary. Retrying tools and tools with invalid output roll back staged database
work and reload the runtime state before model continuation.

### Durable human approval

Use Pydantic AI's deferred-tool flow rather than inventing a parallel approval
protocol. Tools that always need approval can use `requires_approval=True`; tools
that need conditional approval raise `ApprovalRequired(...)`.

When a tool needs approval, Pydantic AI returns `DeferredToolRequests`. At that
point `execute_run`:

1. Persists message history and usage. If no terminal verdict wins, it saves
   the pending deferred requests and the location of the history in the
   versioned `agent_runs.metadata_json["approval_state"]` snapshot and commits
   `awaiting_approval`. The snapshot records the `conversation_messages`
   sequence range the run's history spans and a SHA-256 digest of those rows,
   not a copy of the history.
2. Inspects the committed run row. Only a durable `awaiting_approval` result
   emits `tool.approval_required` and returns actionable deferred requests.
3. Emits final status from the committed verdict and returns without keeping
   a long-lived process open. Nothing after the commit can change the run's
   status: a later failure leaves the run waiting for its approval.

For deadline and cancellation handling, see
[Finalisation and interruption](../implementation/agent-runs.md#finalisation-and-interruption).

Resume is a fresh entry: `POST /agent-runs/{id}/resume` with the decision re-enters
`execute_run`, which rebuilds the history from the snapshot's row range and continues
by passing `message_history` and `DeferredToolResults` back to Pydantic AI. The
rebuild closes earlier unanswered tool calls but leaves the pending approval calls
open. If the rows no longer match the digest, or a pending call doesn't appear
exactly once with its reviewed name and arguments, the worker refuses the resume
when it claims the continuation: the stream ends with an error and nothing runs. Approved
decisions may include `override_args`; these are mapped to
`ToolApproved(override_args=...)` so an operator can correct a proposed tool call before
execution. Denials use `ToolDenied` with explicit model-facing text that states
the action did not run and includes the operator's reason when provided. This
framing remains necessary because provider adapters don't preserve the typed
`denied` outcome. This reuses the existing `RUN_STATUS_AWAITING_APPROVAL` state for scheduled
runs and the generic run status for interactive runs.

### Vendor confirmations

Some vendor MCP servers, such as Google's Workspace servers, ask the person
to confirm a call before they run it. The vendor returns a form and an opaque
`requestState` and runs nothing. Praxis treats that as an approval request,
so the run suspends and resumes through the flow above, including for runs
with nobody watching.

- The wrapper's `with_vendor_confirmation` (`services/integrations/mcp/`)
  raises `ApprovalRequired` with `kind: "vendor_confirmation"`. The saved
  state holds the form, the `requestState`, the exact arguments sent, and the
  person whose connection the call uses.
- The approval projection adds `vendor_confirmation` (title, plain-Markdown
  message, and choices) to the pending approval, on both the stream event and
  reload. The tool row shows one button per choice instead of Approve and
  Decline. The card keeps the tool's own title and shows the provider presenter's
  `renderVendorSummary` of the request, or read-only argument fields without
  one. The vendor's message follows in an alert. The form parser rewrites the
  vendor's tool identifier, such as `trash_file`, as "Trash File".
- An allowing choice is a resume decision of `approved` with `vendor_choice`
  and no `override_args`. Only the connection's owner can send one. The tool
  then repeats the saved call with `requestState` and `inputResponses`, never
  rebuilt arguments, because the vendor binds the answer to the arguments
  its form showed. A fresh form in reply suspends the run again.
- When an approver changed the call before the vendor asked, dispatch saves
  the arguments that ran as `reviewed_args` on the confirmation. The card
  shows them, and the answer resumes the tool with them, so its audit record
  and checks match the call the vendor confirmed.
- A refusing choice, such as Google's `DENY_ONCE`, is an ordinary `denied`
  decision. Like Decline, it first asks for an optional message, which the
  agent sees with the refusal. Praxis doesn't call the vendor for it: the
  vendor ran nothing, its pending request expires, and the call doesn't count
  against the vendor's quota.

Editable approval formats are `text`, `multiline`, `markdown`, `html`,
`number`, `list`, `keyvalue`, `records`, `entity`, `entity_list`, `datetime`,
and `boolean`. `bytes` and `url` remain display-only. Date-time edits preserve
local date-time strings, including seconds when supplied, without offsets or
zones. Boolean edits preserve JSON booleans. The server validates effective
values before direct and nested resume, including approvals without edits.
Secondary scalar fields may be absent or null. Primary fields require values.
See the [tool dispatch contract](../implementation/tool-dispatch.md) for the
validation and editor rules.

Only persist JSON-serializable message/state data that we know how to rehydrate.
Do not store opaque Pydantic AI runtime objects in run metadata.

## Backend package layout

The backend package follows existing conventions: thin routes, one operation
per file, domain logic in `services/`, and reusable helpers in
`services/SERVICE/utils.py`.

Replace `SERVICE` with the service directory name. The package layout is:

```
apps/api/
  routes/
    agents/
      list_agents.py           # GET /agents
      create_agent.py          # POST /agents
      get_agent.py             # GET /agents/{id}
      update_agent.py          # PATCH /agents/{id}
      delete_agent.py          # DELETE /agents/{id}
    conversations/
      list_conversations.py    # GET /conversations
      get_conversation.py      # GET /conversations/{id}
      create_conversation.py   # POST /conversations -> text/event-stream
      create_turn.py           # POST /conversations/{id}/turns -> text/event-stream
      list_messages.py         # GET /conversations/{id}/messages
      get_active_run.py        # GET /conversations/{id}/active-run
    agent_runs/
      get_approval_state.py    # GET /agent-runs/{id}/approval-state
      resume_run.py            # POST /agent-runs/{id}/resume
  services/
    agents/
      __init__.py              # re-exports operations
      list_agents.py           # workspace-scoped agent listing
      create_agent.py          # create workspace agent config
      get_agent.py             # read workspace agent config
      update_agent.py          # update workspace agent config
      delete_agent.py          # soft-delete workspace agent config
      schemas.py               # public agent config contracts
      utils.py                 # agent config validation helpers
      runtime/
        execute_run.py         # the core execution path (above)
        sinks.py               # EventSink, StreamSink, NullSink
        streaming.py           # POST-compatible SSE frame parsing/draining helpers
        events.py              # server side of the stream protocol
        approval_events.py     # approval-required + deferred-tool resume event replay
        approval_state.py      # durable approval-state metadata serialization
        capabilities.py        # Pydantic AI AgentCapability assembly
        context.py             # RuntimeDeps exposed to tools and capabilities
        delegation.py          # allowlisted agent-as-tool delegation
        heartbeat.py           # lease renewal for detached/inline long runs
        load_context.py        # DB row loading for run, conversation, agent, actor
        loop.py                # Pydantic AI agent construction + event driver
        run_manager.py         # strong references for detached turn/resume tasks
        run_persistence.py     # run lifecycle/message/usage persistence
        worker.py              # detached interactive turn and resume workers
        tools/
          contract.py          # define_tool(): zod-equivalent IO validation + approval mode
          registry.py          # tool catalog + per-turn active-tool gating
        persistence.py         # ConversationMessage read/write, stable ids, abort-safe saves
      models/
        registry.py            # model catalog (single source of truth, Python-owned)
        factory.py             # provider/model -> Pydantic AI Model instance
        resolution.py          # per-agent resolution + the naming use case
        utils.py               # provider credential seam
  workers/
    main.py                    # worker entrypoint: supervises both runner loops
    agent_runner.py            # scan -> claim -> execute_run -> mark complete
    job_runner.py              # generic jobs queue loop
```

### Provider/model abstraction

- **One catalog, Python-owned.** A hard-coded registry module (`models/registry.py`)
  is the single source of truth, with no database table.
  Model selection lives on the agent row (`model_provider`/`model`/`model_settings`),
  so delegating to an agent automatically inherits its model. An agent with no
  model uses the workspace default model, which owners and admins set in
  workspace settings, and otherwise the `DEFAULT_MODEL` setting. Each missing
  agent field takes the matching field of that default, and agent validation
  applies the same rule. A new workspace default must be a model this
  deployment's configured providers can run. The catalog
  response reports that effective default as `defaults.agent_model`. Non-agent utility
  cases still resolve through the same catalog/factory seam: conversation naming
  uses settings constants, while native helper tools can take provider/model as
  runtime tool arguments. The SPA reads model metadata from the API and never
  re-encodes it, so the catalog cannot drift between languages. Each catalog
  entry has a hand-assigned model type: light, standard, powerful, or max. The
  catalog response maps each configured provider to its default model for every
  available type. The agent form presents the provider and model type, while
  the full model list stays in the Advanced section. The Agents table shows
  each catalog-backed selection by provider and model type instead of its model
  name.
- **Library:** Build the loop on **Pydantic AI** because it provides typed
  tools, structured output, streaming, and multiple providers within the
  existing Pydantic stack. Keep `execute_run` independent of provider-library
  details. This boundary supports replacing the provider layer without
  changing the execution path. LiteLLM is the preferred replacement if
  Pydantic AI no longer covers the required providers.
- **Vertex AI transports:** `GOOGLE_VERTEX_AI`, `ANTHROPIC_VERTEX_AI`, and
  `VERTEX_PARTNER_MODELS_ENABLED` select the transports described below.
  Agent provider labels append "via Google Cloud" from catalog transport
  metadata. Google models use the Gemini Developer API with an API
  key by default. When `GOOGLE_VERTEX_AI` is enabled, they use Vertex AI with
  Application Default Credentials. `GOOGLE_VERTEX_LOCATION=auto` selects
  catalog defaults: `global` for Gemini Helium, which Vertex doesn't serve from
  `eu`, and `eu` for other Gemini chat models. A default never picks a model
  that `auto` would route outside the EU. Embeddings retain `global` under `auto`. An explicit location
  overrides the defaults and must be supported by the selected Gemini model.
  Unsupported combinations fail before client construction, without region
  fallback. The SDK routes `eu` and `us` through multi-region hostnames.
  The project
  resolves from `GOOGLE_VERTEX_PROJECT`, then falls back to `GCP_PROJECT_ID`.
  The model catalog, native helper availability, and Google embeddings follow
  the same switch, so transport selection does not change agent or tool
  contracts. Vertex calls share a process-owned Google client per stable
  configuration, closed during API, worker, and eval shutdown. Usage-ledger
  attribution and public-rate pricing are keyed by the Google provider and
  model, independent of the selected transport.
- **Transport-aware model IDs:** The catalog keeps a stable provider and model
  alias for application contracts. A catalog entry can also declare a
  provider-facing `vertex_model` ID. When a provider uses the `google-cloud`
  transport, resolution requires that ID to contain non-whitespace text. The
  catalog omits entries without one, and direct resolution fails closed. The
  resolved model carries the provider-facing ID into the factory, so callers
  do not reconstruct or bypass transport selection.
- **Anthropic transport:** `ANTHROPIC_VERTEX_AI` routes Claude through
  `AsyncAnthropicVertex` with Application Default Credentials. Its project
  follows the shared fallback, and `ANTHROPIC_VERTEX_LOCATION` defaults to
  `global`. Model IDs come from the documented Model Garden cards, including
  IDs without date suffixes. Claude clients share the retrying HTTP client and
  close with Google clients during API, worker, and eval shutdown. Prompt-cache
  defaults remain enabled; Pydantic AI applies per-block caching on Vertex.
  Native web fetch excludes Anthropic on this transport.
  Web search and classification remain available when their default helper
  models are listed. Usage attribution retains the Anthropic provider and
  catalog model. `ANTHROPIC_VERTEX_MODELS` lists the Claude models the
  project can use; the catalog, defaults, and resolution exclude the rest.
  Enable each model in Model Garden before use and select a location
  supported by that model.
- **Partner transports:** `VERTEX_PARTNER_MODELS_ENABLED` enables the cataloged
  Meta, xAI, and Mistral models listed in `VERTEX_PARTNER_MODELS`. Resolution carries a stable catalog alias and
  an immutable transport kind, model ID, project, and supported location.
  Meta Llama 4 uses Chat Completions in `us-east5`; Grok 4.20 uses the same API
  in `global`. Both Llama entries default to `max_tokens=8192`; Vertex rejects
  requests without an output limit. Llama schemas move typed dictionary-value
  constraints into descriptions because Vertex rejects schema-valued
  `additionalProperties`; local Pydantic validation retains those constraints.
  Muse Ember 1.1 uses Meta's publisher Responses API in `global`, through
  Pydantic AI's Responses model, and has no European endpoint.
  Mistral Small uses publisher `rawPredict` and `streamRawPredict`
  in `europe-west4`, with `us-central1` available as an override. Defaults
  prefer European endpoints where supported; Llama 4 and Grok 4.20 have no
  supported European regional endpoint. Its payload
  uses the unversioned model name and `max_tokens`; the endpoint retains the
  publisher and version. Pydantic AI's existing chat model owns messages,
  tools, structured output, streaming, and actual usage parsing.
  `VERTEX_PARTNER_MODEL_LOCATIONS` maps provider-qualified catalog aliases to
  supported locations. Shared startup, catalog, and resolution validation
  rejects unknown aliases, unsupported regions, and missing metadata.
  The removed `VERTEX_PARTNER_LOCATION` setting fails with migration guidance.
  Authentication loads and refreshes ADC off the event loop under a lock.
  Mistral HTTP clients are keyed by endpoint configuration and retry policy;
  Meta/xAI share an unbound HTTP client. Shared Vertex shutdown closes them.
  No request changes shared location settings or falls back to another region.
  Partner models retain maker/alias usage attribution and join no native helper
  provider sets. Grok public-rate estimates use the base context tier because
  daily usage buckets cannot distinguish its doubled rate above 200K input
  tokens. Mistral Medium is outside the selected model set.
- Provider HTTP retries have one owner. The shared transport bounds actual
  attempts with `LLM_HTTP_RETRY_MAX_ATTEMPTS`, including the first request.
  Anthropic, OpenAI, Azure, and partner SDK retries are disabled. Direct Gemini
  uses one SDK attempt over that transport; Google Vertex retains its
  SDK-owned retry policy. Backoff and `Retry-After` waits remain bounded by
  the configured wait limits. Exhausted HTTP responses reach the SDK intact,
  including their status and body; connection failures remain connection
  failures. Run failures persist and emit safe codes for each provider error
  category, such as `model_rate_limited`, `model_quota_exceeded`, and
  `model_content_blocked`, without provider bodies or project details.
- Infrastructure provider settings live in `core/settings/providers.py`.
  Large language model (LLM) configuration remains separate and includes the
  model catalog and credentials.

### Use of Pydantic AI

Use Pydantic AI as the runtime foundation, not merely as a provider wrapper:

- Build agents with explicit `name=` values so traces and audit logs are
  distinguishable once multiple agents exist.
- Use `deps_type=RuntimeDeps` and `RunContext[RuntimeDeps]` to pass workspace,
  user, conversation, run, tool policy, sink, and service handles into tools and
  dynamic instructions.
- Model specialist-agent calls as Pydantic AI delegation tools. The primary agent
  keeps control of the user-facing turn; delegates return results to it.
- Prefer Pydantic AI's native run APIs: `run_stream_events()` or
  `event_stream_handler=` for live event mapping, `message_history=` for
  conversation continuation, and `iter()` only when the runtime genuinely needs
  step-by-step loop control beyond the event stream.
- Use Pydantic models for structured tool arguments, tool returns, and any
  machine-consumed agent output.
- Treat `Hooks`, `ProcessHistory`, `ToolSearch`, `Thinking`, `WebSearch`,
  `WebFetch`, `MCP`, and `HandleDeferredToolCalls` as Pydantic AI
  `AgentCapability` instances passed through `Agent(..., capabilities=[...])`.
  The assembly seam lives in `runtime/capabilities.py`; only the baseline
  capability set is wired today.
- Use `Hooks` for audit emission, stream fan-out, model-request policy,
  provider-call observability, and pre-tool validation. This keeps cross-cutting
  concerns out of route handlers and individual tools.
- Use `ProcessHistory` or a `before_model_request` hook for context trimming,
  redaction, and old-message summarization. The runtime registers a per-turn
  `ProcessHistory` closure that trims prior stored history at stable, chunked
  user-turn watermarks. When a trim first reaches a persisted message-id
  watermark, the completed turn enqueues an idempotent
  `conversations.summarize_history` job. The job frames the dropped span as
  untrusted data, folds the prior watermark summary when advancing, and stores
  one bounded automatic summary for the next turn. The closure injects at most
  that exact stored summary, so the prefix stays byte-stable between watermark
  advances. The closure also keeps each request inside a token budget:
  `AGENT_HISTORY_CONTEXT_FRACTION` of the catalog `context_window`. It
  estimates the model-visible content of each message from the catalog
  `chars_per_token`, counting tool arguments and results at twice that density
  and ignoring card metadata. When the estimate exceeds the budget, it drops
  the oldest turns in steps of a quarter of the budget, so a few very large
  turns trim as reliably as many small ones and the prefix stays cacheable
  between steps. It can drop every earlier turn when the run opens with a
  fresh prompt. It never edits or removes messages inside a kept turn, which
  keeps tool pairs valid; Pydantic AI asks Anthropic to drop thinking blocks
  that a trim has unbound. The check runs before every model request, so
  results gathered during a run count. Azure deployments use explicit
  context-window and estimator settings because their deployment names are
  customer-defined. Turn-count trimming still applies.
  If a provider still rejects a request as too long, a runtime hook halves the
  budget, up to three times, and retries the request with the shorter history.
  The run fails with `model_context_window_exceeded` only when no earlier turn
  is left to drop.
  `load_message_history` retains its byte-identical persisted-history contract,
  and summary watermark ids travel beside the provider-visible messages rather
  than inside them. Before either the runtime model or history-summary model
  receives reconstructed history, a model-boundary sanitizer removes legacy
  `integration_resource_id` and `connection_id` keys from integration tool
  calls/results, including Code Mode nested metadata. It does not rewrite
  stored conversation rows, replay payloads, audit data, or arbitrary user and
  non-integration content.
- Use built-in capabilities such as `Thinking`, `WebSearch`, `WebFetch`, and
  `MCP` when they fit. For every optional or specialist capability, explicitly
  consider `defer_loading=True` so long-tail instructions and schemas do not bloat
  normal turns.
- Runtime tools defer loading by default and the model finds them through
  tool search. Set `defer_loading=False` only on common, high-signal tools that
  the model needs on most turns.
- Use Pydantic AI `TestModel` for deterministic runtime tests and `FunctionModel`
  for exact approval, retry, and failure cases. Use `capture_run_messages()` for
  targeted debugging. If Logfire is enabled, instrument Pydantic AI, but treat
  traces as diagnostic data and avoid full HTTP payload capture except for
  targeted debugging.

Code-mode orchestration is described in [`code-mode.md`](code-mode.md): it
builds on raw `pydantic-monty`, not Pydantic AI Harness, which remains a
design reference only.

## The Praxis SSE wire protocol

One streaming POST per turn: the request carries the user message; the response
is `text/event-stream`. The client reads `response.body` — not `EventSource`, so
POST works.

A browser tab keeps one live stream per workspace. Sending a turn in another
conversation detaches the current stream; that run continues on the server and
its conversation recovers through durable reads. A second turn in the same
conversation, or while a new conversation is still being created, is refused.

Each event: SSE `event:` = type, `data:` = JSON carrying `run_id`,
`conversation_id`, and a monotonic `seq`.

`services/agents/runtime/stream_protocol.py` is the authoritative contract for
event names, payload fields, enum values, and representative frames. Its export
script writes the checked-in browser contract to
`apps/web/tests/features/conversations/stream/fixtures/`. The backend check
compares those artifacts with the models. The frontend check verifies that the
handwritten parser accepts representative, minimal, nullable, and nested
contract forms and rejects missing required fields. Run
`make stream-protocol-export` after changing the contract.

The payload models cover conversation creation and updates, run status,
assistant text and thinking messages, tool calls and results, tool progress
stages, approval details, Code Mode workflow state, errors, and terminal
completion. `tool.progress` is live only: it names the current stage of a
running call, and the client ignores it for calls that aren't running.
Approval payloads include replay arguments, nested workflow parents,
delegated-run context, and untrusted-content provenance when those values
apply. `tool.call.args` and `tool.result.result` remain JSON values because
individual tool contracts own their shapes.

The protocol is versioned so client and runtime can evolve independently. The
backend sends `X-Praxis-Stream-Version: 1` on turn streams and exposes that
header through cross-origin resource sharing (CORS) for the Vite client.

## Frontend (Vite single-page application)

`apps/web` is a Vite React SPA with TanStack Router and TanStack Query. The
runtime-facing frontend lives mostly under `src/features/conversations` and
`src/features/agents`.

The live conversation surface shows the primary conversation agent, but not an
inline agent picker. Agent selection belongs in conversation creation and
conversation settings. Delegation to specialist agents appears as tool activity
and child transcript links, not as a second assistant competing in the composer.

```
apps/web/src/features/
  conversations/
    api/                       # typed REST/SSE calls for conversations and runs
    stream/
      protocol.ts              # typed event facade checked against backend schema
      sse.ts                   # POST-compatible SSE parser
      reducer.ts               # stream events -> render state
      use-agent-stream.ts      # create, turn, and resume stream orchestration
    components/                # messages, composer, tool/delegation rows, approvals
    routes/                    # conversation list/detail/new conversation
  agents/
    api/                       # typed agent CRUD calls
    components/                # forms, runtime tools, delegation allowlist
    routes/                    # agents list/detail/new agent
```

- **`useAgentStream`** owns the stream lifecycle: POST a conversation
  create/turn/resume request, read the SSE body, fold events into render state,
  and expose stream state/actions to the route shell.
- **Server state:** TanStack Query for REST. **Routing:** the existing TanStack
  Router setup.
- **The backend owns the stream contract.** Regenerate the checked-in schema
  and samples after changing a payload model. `make check` rejects stale
  artifacts. `pnpm check` verifies the handwritten parser against the
  checked-in contract but does not load Python models.

### Authentication, CORS, and cookies

The SPA is a separate origin from the API in dev. Per repo policy we never relax
CORS/cookie/CSRF for convenience:

- **Production:** serve SPA and API **same-site** behind one domain (reverse proxy:
  `/` → static SPA, `/api` → FastAPI) so session cookies stay first-party. No CORS
  needed.
- **Local dev:** explicit allowed origin for the Vite dev server + `SameSite=Lax`/
  credentialed fetch, configured in settings — not a wildcard.

## Implemented scope

The production runtime includes scheduled and interactive runs, approval
pause/resume, cooperative cancellation, bounded tool results, single-level
delegation and sub-agents, provider retry and usage limits, history trimming and summaries,
skills, files, knowledge retrieval, memory, audited tool dispatch, and opt-in
OpenTelemetry/Logfire instrumentation. The web app exposes the corresponding
conversation, approval, agent, schedule, tool-catalog, and audit surfaces.

Code-mode orchestration is described in [`code-mode.md`](code-mode.md): it
builds on raw `pydantic-monty`, not Pydantic AI Harness, which remains a
design reference only.


## Runtime replacement boundary

Execution owners and durable approval reservations require compatible API and
worker versions. An old process can overwrite a new owner's lease, so a rolling
replacement is not a safe default for these metadata changes. Stop old API
instances and worker executions before admitting replacement invocations.
Preserve parked interpreter state and staged approval content during the pause.
Client-first payload compatibility does not remove this execution boundary.
