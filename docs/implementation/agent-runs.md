# Agent runs and conversation state

Read this before changing run completion, approval expiry, active context,
or conversation recovery. For the execution design, see
[agent runtime architecture](../architecture/agent-runtime.md) and
[streaming ownership](../architecture/agent-turn-streaming.md).
Backend paths are relative to `apps/api/`; frontend paths to `apps/web/`.

## Skill history

Stored skills load through the `load_skill` tool, so their instructions live in
an ordinary tool return. A document can be read only after a successful
`load_skill` for that skill appears in the conversation's history. Internal
skills remain deferred capabilities loaded with `load_capability`.

## Context pressure and history retention

Runtime setup estimates loaded history and assembled instructions against the
configured model window once per turn. Stable user-turn watermarks select the
matching stored summary. Skill and capability load pairs survive trimming and reload.
Disabling compaction retains the full history.

Pydantic AI's `RunContext.context_window_used` does not drive compaction.
It describes the last response, can remain high after trimming, and can refer
to another model or window. It also excludes subsequent prompt and tool-result
additions. The character estimate remains approximate and is not recomputed
for every model request within a turn. Observed-pressure adoption is rejected;
the existing estimator, configured windows, and summary lifecycle remain.

## Run lifecycle and context

The following contracts apply in this area:

- The agent runtime lives in `services/agents/runtime/`: SSE streaming with a
  versioned event protocol, run persistence, approval state
  (`DeferredToolRequests`/`DeferredToolResults`), capabilities, cooperative
  cancellation, and agent-to-agent delegation under `runtime/delegation/`.
  Terminal lifecycle transitions stamp a separate six-value `outcome` and
  bounded `completion_json` at the shared agent-run transition choke point;
  the transition refreshes under a row lock so the first terminal verdict is
  authoritative. `transition_run_status` is the only writer of
  `AgentRun.status`, including the claim that resumes a parked approval; a
  contract test rejects direct writes in the agent-run packages. Final
  changes clear the lease but keep `owner_instance_id`, which records the
  invocation that settled the run and lets finalisation tell its own output
  from a stale invocation's. Do not widen the six run statuses to represent completion
  verdicts. Required schedule completion contracts are copied into server-owned
  run metadata, inject their bounded criteria as a dedicated runtime system-
  instruction block (never into the visible user prompt), and
  mount the non-configurable internal `report_completion` tool only for that
  run. The tool saves its report under `completion_report` in run metadata,
  and the final status change copies it into `completion_json`, so only
  finished runs carry `completion_json`. Its pass/fail/missing-report verdict
  is resolved during successful finalisation. Once mounted, the tool is always available and auto-executed
  regardless of workspace tool settings, role write policy, or the run
  side-effect envelope. The first accepted report is authoritative; later
  report attempts fail without replacing its evidence.
  Optional schedule `max_requests` and `max_total_tokens` completion-contract
  budgets may only tighten the resolved model/platform `UsageLimits`; they
  never widen defaults. Delegated starts and continuations copy the actual
  parent limits and intersect them with the child's limits. Each non-null
  ceiling is an absolute cumulative limit, including child `max_steps`; it
  does not allocate a fresh allowance to each specialist. Approval continuations
  must restore the run's persisted
  cumulative Pydantic AI usage so those limits apply across the whole generic
  run, not once per resume segment. A tripped limit fails the run with outcome
  `budget_exhausted` and records its allowlisted kind, limit, scope, and available
  observed token and request counts in bounded completion evidence.
  Budget declarations remain within the largest integer
  that round-trips losslessly through JSON and the TypeScript schedule editor.
  Parked approvals expire through the generic jobs harness after
  `AGENT_RUN_APPROVAL_EXPIRY_DAYS` (default 7; 0 disables), which fails the run,
  clears durable approval state, and transactionally enqueues retryable staged
  write-content cleanup. The deadline is `agent_runs.approval_expires_at`,
  which `transition_run_status` sets on entry to `awaiting_approval` and
  clears on every other change, so no later write to a waiting run can extend
  consent. Check constraints allow the deadline only on `awaiting_approval`
  rows and the `approval_continuation` reservation only on `running` rows. Lease reaping also queues that cleanup before clearing
  a resumed run's approval state. Resume reserves the locked run as `running`
  before its SSE response begins. The conversation active-run read exposes the
  parked run's expiry deadline and always treats an existing active run as the
  latest run, so an older terminal outcome cannot replace a new stream.
- Direct conversation creation may include an `active_context` selection. It
  must be validated and persisted after the conversation is flushed but before
  its first run is created, so the initial turn resolves the selected context.
  Every active workspace member, including `read_only`, may select context;
  tool dispatch separately enforces whether that member may perform read or
  write effects.
- When creation sends `active_context: null`, the server resolves the
  actor's default with `resolve_default_context_targets` and saves the result
  as ordinary selection rows. The first default that is set applies, and they
  never merge: the agent's (`agents.default_active_context`), then, in a
  shared workspace, the actor's own
  (`workspace_memberships.default_active_context`), then the workspace's
  (`workspaces.default_active_context`). The audit event's `source` is
  `agent_default`, `member_default`, or `workspace_default`. An agent default
  applies even when none of it resolves for the actor. An explicit
  `{"targets": []}` means none and skips the default. The web composer loads
  the resolved default for the chosen agent
  (`GET /integrations/context/default?agent_id=`) and sends what its picker
  shows; it sends `null` only when the default hasn't loaded yet. A new
  schedule's form follows the chosen agent's default until the person edits
  the context, and saves concrete targets.
  Resolution drops stale or unusable targets without warning, and turns each
  `personal_provider` target into the first usable resource on the actor's
  own connection for that provider: their own before one they added by address,
  such as a shared mailbox, then active before degraded, then the earliest
  connection, then resource name and ID. For an agent default, a usable
  account that the actor's own default names for that provider comes first. It
  never reads another person's connection. Changing a default never changes an
  existing conversation, saved schedules don't fall back to one, and delegated
  runs keep the root run's selection, not the delegate's default.
- Each run resolves its Brand Kit as it starts: the kit `use_brand_kit`
  recorded on the conversation, the schedule's `brand_kit_id`, or the
  automatic choice. See [Brand Kits](brand-kits.md#the-conversations-kit).
- Context Group membership derives from `Workspace.is_personal`: shared
  workspace groups accept only connections owned by that workspace; personal
  workspace groups also accept the current actor's user-owned connections.
  Standalone resource selection deliberately retains actor-or-workspace
  visibility and must not reuse the narrower group-membership rule.
- A run with the trigger `artifact` makes one tool call for a Home widget or
  an Artifact and uses no language model. `execute_run` gives it the scripted
  model from `runtime/artifact_call.py` on every start and resume, mounts
  only the tool saved in the run's metadata, skips memory recall, and meters
  no usage. Its conversation has the source `artifact`, which
  `get_conversation_for_actor` and `readable_conversation_predicate` never
  return, and the conversation list and the status counts leave out.
  `get_conversation_for_tool_card` returns it to its owner while the run
  waits for approval, for the approval card's searches and previews. A change
  it asks for waits for approval for 10 minutes, whatever
  `AGENT_RUN_APPROVAL_EXPIRY_DAYS` is, and the Artifact sweep then cancels it.
  See [reading through a run](artifacts.md#reading-through-a-run) and
  [actions](artifacts.md#actions).

## Dispatch and streaming transactions

Every agent tool flows through the tool registry and the single dispatch
choke point (`runtime/dispatch.py`), which owns per-invocation audit,
policy/approval enforcement, run envelopes, and bounded tool results. Do
not execute tool logic around it. Interactive turns release their database
transaction before every model request and provider-backed helper call.
Completed model responses and tool-return requests checkpoint their messages and
usage in a short transaction before the next execution step. The SDK node hook
runs in the execution task, so checkpoints never use its database session
concurrently with tools. Each checkpoint has a three-second deadline and checks
the invocation owner under the existing family locks. A tool-return request is
saved before it's sent, and Pydantic AI adds its instruction record
(`instruction-baseline` and `instruction-delta` parts) as it sends it, so the
next checkpoint saves those parts in the row's metadata under
`sent_instructions`. The same applies to the interactive prompt, saved before
the run starts. Never add them to `parts`: Postgres stores the whole column
again when any of it changes, including every attachment, which can exceed the
deadline. History loading puts them back in the message, so a later turn keeps
the same system prompt, and the approval digest covers them. Completed tool calls
commit before the next request; retrying or invalid tool
calls roll back their staged database work and reload runtime state before
model continuation. Each tool gets three retries (`TOOL_RETRIES` in
`runtime/loop.py`), which sub-agents and code mode share. When a tool's retries
run out, the run fails with `tool_retries_exhausted` and tells the user to try
again or say what to change. `RunTaskRegistry` bounds admitted turns per API
process and emits a transient `queued` stream status while a turn waits;
this value is not a persisted run lifecycle status. When a slow reader
fills a stream sink's queue, the sink drops text deltas and keeps every other
event; past its reserve it ends the stream with a `stream_overflowed` error
(see [slow readers](../architecture/agent-turn-streaming.md#slow-readers)).
`InvocationSink` ends open messages before final events. Define stream
event names and payloads in `runtime/stream_protocol.py`, construct those
models at production emit sites, and run `make stream-protocol-export` after
any contract change. `make stream-protocol-check` verifies the checked-in
web test contract without writing files.

## Frontend stream and recovery

The following contracts apply in this area:

- `GET /conversations/{id}/messages` returns each attachment as `kind`,
  `identifier`, and `media_type`, for owners and viewers. File bytes stay in the
  stored model history, and previews load through the file routes with their own
  access checks. Owners never receive model instructions: the route removes the
  `sent_instructions` metadata key and the instruction parts saved inside a
  request. Viewers receive only display parts and the run ID.
- SSE handling lives in `src/features/conversations/stream/`: a hand-written
  parser, a typed versioned event protocol, and a reducer. The parser throws
  on unknown event names, so a new server-side event breaks stale clients.
  Ship the client change first. Checked backend schema and sample artifacts
  live under `tests/features/conversations/stream/fixtures/`; regenerate them
  from the repository root with `make stream-protocol-export`. The transient
  `queued` run status means an
  interactive turn is waiting for API capacity; keep it in stream state and
  map it to persisted `pending` state wherever an `AgentRun` is required.
- Each message page includes a `runs` map of `AgentRunRead` records for the
  run IDs referenced by that page. One indexed query loads those IDs, scoped
  to the authorised conversation and workspace. Deleted or missing runs are
  omitted. Shared viewers retain the existing message projection, which hides
  calls without saved results.
- Unanswered calls from completed, failed, or cancelled runs show **Stopped**,
  including older turns and delegated transcripts. Expanding the card shows
  the saved run reason, with budget copy rebuilt from validated evidence.
  Missing reasons state that the call's outcome is unconfirmed. Saved and live
  tool results take precedence; **Failed** requires a failed result. The active
  run still controls live execution and approval waits. Without a run record,
  an unanswered call shows **Unknown**.
  Saved returns with `outcome: "interrupted"` also show **Stopped**. Their
  expanded card retains the recorded explanation. Unrecognised saved outcomes
  show **Unknown** instead of implying success.
- Failed runs show one notice after their last visible transcript row, even
  when later turns exist or only the user prompt was saved. Notices use the
  same error copy as live failures, including validated budget evidence and
  recovery details. A visible live error or latest-run recovery banner
  suppresses the historical notice for that run ID. Existing recovery banners
  keep their placement. Shared viewers retain their existing presentation.
- `message-parts/timeline.ts` is the pure projection owner for persisted
  messages, live stream activity, approvals, and optimistic user messages.
  Keep `MessageList` focused on rendering and interaction wiring.
- The conversation active-run read also returns the latest run outcome so a
  terminal approval expiry can mark its unresolved tool row stopped and show
  plain-language outcome copy without keeping the conversation blocked. It
  includes the active approval's expiry deadline; schedule one healing read at
  that deadline instead of polling throughout a days-long wait. An active run
  always takes precedence over an older expiry outcome. Pending and running
  heal reads use a four-second interval only while the tab has no connected
  stream for that conversation.

Recovery reads the active run first, then its current approval projection and
messages through workspace-scoped query caches. It publishes the recovered
status after those reads succeed and their approval revisions match. A revision
change between reads retries the sequence. Concurrent refreshes share the
in-flight query. Disconnected stream state yields to durable approvals and terminal
outcomes; a connected stream retains precedence.

Network failures, HTTP 429, and server errors retain two bounded query retries.
After those retries exhaust, recovery waits four, eight, 16, then at most 30
seconds between read sequences. A successful sequence resets the delay.
When the run status loads but the messages fail, the page shows that newer
status, the run's failure reason, and the messages it already has. It stops
after three failed sequences and offers **Reload History**, which only repeats
the reads. While that run is still pending or running, the page keeps reading
every 30 seconds so its status stays current. Refocusing the tab doesn't
restart the reads; a restored network connection does. The page says the history couldn't load and doesn't guess why.
A delegate's activity stops refreshing when a read fails after its retries. The
active-run query owns retries, so dependent reads do not multiply them. Session,
access, and missing-resource errors stop automatic recovery. Intentional
cancellation stops the request. Queries respect tab visibility and online state.
Healthy parked approvals wait for their expiry deadline, with conversation-local
focus and reconnect refresh even when expiry is disabled. Global query defaults
remain unchanged.

An ended stream stays visible until a message page read after the run ended
replaces it. Saved messages alone don't prove that, because checkpoints save
them while the run works.

The route mounts before status and transcript reads, so an initial failure can
recover on the page. The transcript retains its last known content during an
outage and exposes a **Retry** action. Recovery never resends a turn or an approval submission.
After an uncertain approval response or conflict, the submission stays blocked
until the coordinated reads settle. Unavailable projections remain read-only.
An unchanged, freshly recovered proposal permits another explicit decision;
a different revision clears decisions and remounts its editors. Conflicts also
clear retained decisions. An unrelated transcript refetch does not disable a
valid approval projection. A continuously focused parked tab can remain stale
until refresh or submission; the server rejects a stale revision.

## Schedule completion controls

Schedule completion contracts remain opt-in behind the review step's Advanced
disclosure. Criteria are one plain-language check per line; do not expose the
underlying completion JSON or outcome codes in the form. Completion reports
use the shared compact `ToolResultCard` pattern; keep evidence collapsed by
default like other rich tool results. Optional request and total-token
budgets share the same Advanced disclosure. A blank request budget uses the
agent default; a blank token budget uses the default derived from the model,
unless an administrator sets an absolute override.
When the report requirement or a budget is removed, preserve unknown
completion-contract extension data through schedule edits. Run history names
the precise tripped budget when bounded evidence contains it. Keep persisted
budget values within JavaScript's safe-integer range so API-created schedules
round-trip without numeric loss.

## Cumulative usage ceilings

The default total-token backstop is eight times the resolved model context
window, including the configured Azure deployment window.
`AGENT_RUN_TOTAL_TOKENS_WINDOW_MULTIPLIER` changes that multiplier.
`AGENT_RUN_TOTAL_TOKENS_LIMIT` supplies an absolute override; leaving it unset
uses the derived ceiling. Schedule `max_total_tokens` can tighten this ceiling.
Resolved ceilings must fit the safe JSON integer range, up to `2**53 - 1`.

The comparison counts uncached input and output in full, plus cached input
multiplied by `AGENT_RUN_CACHED_TOKEN_WEIGHT` (default `0.1`, range zero to one).
Fractional totals round up for comparison with the integer ceiling. Cache
writes count in full. Raw usage, cost accounting, and separate input/output
ceilings remain unchanged. The request limit stays equal to the agent's
`max_steps`, unless a schedule or inherited ceiling tightens it.

## Progress reviews at the step limit

The agent's `max_steps` ceiling is the only reviewable ceiling. A schedule's
`max_requests` is saved separately as `hard_request_limit`, and it trips
without a review, as do token, tool-call, cost, and duration ceilings.

Before a model request that would cross the run family's step ceiling, an
`after_node_run` checkpoint asks the progress reviewer for a verdict:

- `continue` adds the root run's step limit to the ceiling again.
- A `steer_*` verdict does the same, and queues a fixed Praxis instruction
  into the next model request through `RunContext.enqueue`.
- `ask_person` changes nothing, so the request trips with outcome
  `budget_exhausted`. Completion evidence then includes
  `progress_review: {verdict, reason, reviews_used, limit_reached}`.

A reviewer exception or a timeout (`AGENT_RUN_PROGRESS_REVIEW_TIMEOUT_SECONDS`,
default 20) asks a person. After `AGENT_RUN_PROGRESS_REVIEW_MAX_GRANTS`
extensions (default 4, range 0 to 10), the run asks a person without calling
the reviewer or recording a review, and the evidence sets `limit_reached`.
A value of 0 turns reviews off for the whole platform. When a specialist's
review asks a person, the shared ceiling trips and the whole run family pauses.

The agent's `progress_reviews_enabled` setting (default on) is in the agent
form's Advanced section as **When It Reaches Its Step Limit**. When it's off,
the step limit pauses for a person, with no review and no `progress_review`
evidence. The root agent's setting covers the whole run family. Steps that
were already granted stay in force when a continuation finds the setting off
or the platform cap at 0.

### The reviewer

`runtime/progress_review/digest.py` builds a deterministic digest of at most
12,000 characters:

- the agent's name, an instructions excerpt, the task, and any schedule
  completion criteria;
- a ledger of the turn's tool calls with capped arguments, the outcome, and the
  result size, but never the result body;
- signals for identical repeated calls, a streak of failed calls, and steps
  with no new tool call;
- the agent's latest message.

Untrusted values are collapsed to one line and wrapped in the shared untrusted
frame. When a specialist reaches the limit, the digest also describes the
delegating run. Each ledger gets an equal share of the space the other parts
leave, up to 4,000 characters, so the digest is never cut inside a frame. A long
ledger keeps its first calls and its most recent ones.

The task is the latest prompt from a person, up to 2,000 characters. The
person's earlier prompts follow, newest first, so a short follow-up such as "go
ahead" is judged against its brief. They get up to 2,000 more characters, or
1,000 for a delegating run. A specialist's section has only its delegated task,
in an untrusted frame. Steer messages, automatic history summaries, and content
that arrives with a tool result never count as a person's prompt.

Environment settings choose the reviewer, like the other utility models:

- `AGENT_RUN_PROGRESS_REVIEW_PROVIDER` (default `openai`) and
  `AGENT_RUN_PROGRESS_REVIEW_MODEL` (default `gpt-6-luna`). The production
  credentials check includes this provider.
- Providers `openai` and `google` ask their Decisions API one `choice`
  question over the five verdicts. They use Pydantic AI's
  `OpenAIDecisionsModel` and `GoogleDecisionsModel`, which validate the
  answer. `ALLOW_MODEL_REQUESTS` blocks both. Each API serves one model, so
  `openai` always uses `gpt-6-luna` and `google` always uses
  `gemini-decision-2`, whatever the model setting says. Decisions returns no
  text, so the reason is the chosen verdict's description. A confidence below
  `AGENT_RUN_PROGRESS_REVIEW_MIN_CONFIDENCE` (default 0.6) asks a person, and
  so does an OpenAI refusal. Gemini reports a safety block as an HTTP error,
  which asks a person through the reviewer-failure path.
- Gemini Decisions runs on either Google transport. On Vertex it is in Preview
  (see [Gemini Decision 2](model-providers.md#gemini-decision-2)).
- Structured-output reviewers, such as `anthropic` with `claude-haiku-5-5`,
  return a verdict, a reason, and optional guidance of 300 characters at most.

Reviewer calls don't use prompt caching, because each digest is unique and a
cache write would never be read back. OpenAI Decisions requests set
`prompt_cache_options.mode` to `explicit` with no breakpoints. Gemini
Decisions has no context caching. Structured
reviewers override the agent default with `cache: False`.

Steer messages start with fixed Praxis text, add the strongest signal, and
append any reviewer guidance inside an untrusted frame. Each reviewer call
records an `ai_usage_events` row with purpose `run_review`, attributed to the
run that reached the limit. Each review writes one `agent_run` audit event on
the root run with a system actor, the verdict, and the requests granted.

One grant on the root run's execution control covers the whole run family.
Every step-derived request ceiling, including each specialist's local and
inherited ceiling, adds the live grant, because specialists count against the
shared cumulative usage. A specialist whose own `max_steps` is stricter still
trips locally without a review. A lock serialises reviews. Once a review has
asked a person, no other run in the family is reviewed at the same ceiling:
its next request trips instead.

### Reviews in the conversation

Each review writes a transcript row in the conversation of the run that
reached the limit, so a specialist's review appears in its own conversation.
The row has role `system`, metadata source `progress_review`, and one
`progress-review` part with the verdict, reason, steer text, and review
number. History loaders read Pydantic AI rows only, so models never see it.
The root run's stream also sends a `progress.review` event with the row's ID,
so the live row and the saved row are the same item. Specialists stream to a
null sink. The parent's delegation card reads the specialist's conversation,
refreshing while it runs, and shows its reviews in order between its tool
calls.

A steer request carries `metadata.progress_review_steer`, which Pydantic AI
doesn't send to the model. The digest skips these requests when it finds the
task, and the web app hides them, because the review row shows the steer
text. Shared viewers get the review parts, including the steer text, and only
the marker from the steer request.

When a review asks a person, **Paused to Check In** shows the reviewer's
reason. When `limit_reached` is set, it says how many times the run was checked
and asks the person to reply **Continue**. Schedule run reads include
`progress_reviews`, the review count, and run history shows "Checked N times"
next to the outcome.

### Saved review state

Each review is saved in root run metadata under `progress_reviews`, with the
granted total and at most one entry per grant plus a reviewer's hand-back.
When a Decisions answer falls below the minimum confidence, the entry also keeps
the choice it wasn't sure of (`unsure_choice`) and its `confidence`.
The checkpoint builds the next history, saves it, and only then replaces the
live grant, so a failed save never leaves granted steps that aren't on record.
Continuations restore it, so an approval resume keeps its granted steps.
This is the one, evidenced exception to the rule below that saved ceilings
never widen: the saved `effective_usage_limits` snapshot keeps the base step
limit, and the grant is added on top. Run creation rejects caller-supplied
`progress_reviews` metadata.

Runtime preparation stores a validated, versioned `effective_usage_limits`
snapshot in server-owned run metadata before model execution. Each continuation
intersects saved ceilings with newly resolved settings and inherited limits.
Settings edits can tighten an accepted run but cannot widen its saved ceilings.
The snapshot also saves the cache weight. Continuations reuse that weight,
and specialists inherit it with the parent's absolute ceiling. A snapshot
without a cache weight retains full-token counting.
Run creation rejects caller-supplied effective-budget metadata.

The root worker restores cumulative usage once. Every specialist receives the
same accumulator; saved child usage is never added to it. Completion reporting
and schedule criteria remain root-owned. The shared composition helper guards
the SDK field inventory, takes numeric minima, and preserves enabled token
counting. The runtime sets only request and total-token ceilings.

Request limits apply at the framework model-request boundary. An approved action
produced by the last permitted request can settle before the next model request
is refused. Denials retain their separate consent handling. A terminal exhausted
root cannot resume or start another specialist.

Framework checks produce typed budget evidence. An inherited limit failure
propagates through delegation and ends the root with `budget_exhausted`, including
after approval continuation. A stricter child-only limit can return a bounded
specialist failure while the parent retains its own budget. Recovery evidence
remains available when approved work stops.

Token ceilings use observed provider usage. An already-streaming response can
overshoot its ceiling before stopping; these limits are not a preflight token
or monetary guarantee. Observed exhaustion stops further model/tool continuation.
Invocation metering still records partial responses under each agent's model.

For a total-token stop, `completion_json.observed_total_tokens` records the
cache-weighted count checked against the ceiling. It includes the response
that crossed the ceiling, which Pydantic AI does not count as a request, so
the public evidence omits a request count. The typed exception copies the
value at the failure boundary, including inherited specialist failures.
Public counts are bounded to zero through `2**53 - 1`; they do not replace raw ledger usage.
Exception text is never parsed for budget evidence.

The live error message and reloaded transcript show the counted tokens and
ceiling, followed by: "Start a new conversation or shorten the context
to continue." Run history shows the same complete message on desktop and mobile.
The frontend rebuilds it from validated completion evidence. Historical records
without observed counts retain their saved message. A reloaded limit alert stays
visible even when no transcript messages were saved, and an active run takes
precedence over an older failure.

Legacy runs without a saved snapshot acquire one from the limits resolved on
their next execution, including any retained schedule contract. Historical
settings cannot be reconstructed. This rollout limitation applies until those
runs finish or receive their first effective snapshot.

## Context selection controls

The following contracts apply in this area:

- The conversation composer exposes active integration context for both new
  and existing conversations, including for read-only members.
  New-conversation selection stays local until it is submitted atomically with
  the first message.
- When the agent selects an account itself, the composer's picker refetches as
  soon as the `set_active_context` result arrives on the stream. See
  [agents that select context](tool-dispatch.md#agents-that-select-context).
- In shared workspaces, the Context Group picker hides resources from personal
  connections. Standalone context selection may still show those resources in
  conversations and schedules; do not reuse the group filter for that picker.

## Finalisation and interruption

Admission claims an opaque invocation UUID before queueing. The same identity
owns the lease and usage settlement. Renewal matches the run, workspace, user,
and current owner, and rejects an expired lease. Renewal cannot claim work.

Each continuation has a monotonic execution deadline derived from its durable
start. The default 1,200 seconds includes queue time. Approval waiting is
excluded, and reservation starts the resumed continuation clock once.
Specialists share the root's remaining deadline. Finalisation cleanup has its
own bounded wait outside the execution deadline.

`AGENT_MAX_DELEGATION_DEPTH` accepts zero to disable delegation or one for
direct specialists. The schema enforces the same ceiling: `delegation_depth` is
0 with no `parent_run_id` and 1 with one, and deleting a parent deletes its
children. Deeper chains need a migration, because family locking and settlement
reach only the root and its direct children. The heartbeat interval must stay
below the lease TTL.

Fresh permission reads precede model and tool requests. Failed reads cannot
authorise another request. Heartbeats retry database failures only within the
last confirmed lease window. An external request already accepted by a provider
can complete after local stopping; the runtime does not replay it automatically.

Family mutations lock the root before children in ID order. Cancellation,
permanent failure, and abandoned-run recovery settle non-terminal descendants
through `parent_run_id`, preserving completed children. When a child's
execution raises instead of settling itself, the delegation tool fails the child
in its own transaction before it reports the failure to the parent, so the
parent never finishes beside an unfinished child. Cleanup jobs are queued
before suspended metadata is cleared. A root with unfinished children records
blocked recovery instead of successful completion.

The committed run row controls final status, error events, and delegated
results. Completion, suspension, failure, and cancellation preserve an earlier
terminal verdict and its completion evidence. A suspension that loses this
race retains execution messages and usage but returns no actionable approval
requests. Delegation propagates approvals only when both the committed status
and deferred output describe an approval wait. If a resumed delegate becomes
unavailable, the locked child row still controls failure results. A completed
child remains completed, but unavailable-target output is not returned.

Finalisation of a completed or suspended run has a 30-second wait bound,
because its save time grows with the history. A stop still cancels it at
once. Failure settlement has a three-second bound. Cancellation during
execution or failure settlement follows the same interruption path and
preserves the original cancellation signal.
During interruption, the execution task rolls back its own session
within a three-second bound, then starts isolated settlement. The isolated
task has three seconds to finish and three seconds to cancel and join.
Repeated cancellation does not restart these deadlines. Cleanup that resists
cancellation remains explicitly supervised and owns its session until it exits;
it cannot use the execution task's session. Python cancellation still
propagates. Process shutdown settles usage without recording a human stop.

Each invocation's `ExecutionControl` moves through `queued`, `executing`,
`finalising`, and `released` only through `advance()`, which refuses a
backward change, so a released invocation can't start executing again. The
control also holds the one reason the invocation stopped, and the first
reason wins. `RunTaskRegistry.cancel` records a person's stop on the control
before it cancels the task, so a stop that arrives while the task is closing
is still a person's stop. `cancellation_reason()` reads the control, then
its root's (for a specialist), and only then the cancel message.

A cancel reaches a run hosted by another process over Postgres
`LISTEN/NOTIFY`. `request_agent_run_cancellation` calls `pg_notify` on the
`agent_run_cancel` channel for the run and each cancelled child inside the
cancelling transaction, so Postgres sends the notification only if the cancel
commits. The payload is the run ID only. Each API and worker process holds one
dedicated listener connection outside the pools (`core/notifications.py`),
opened at startup and reconnected with bounded backoff. The handler is in
`services/agents/runtime/run_notifications.py`; the API also uses the connection
to wake its [job lane](workers.md#which-process-runs-a-job). On a notification, the listener looks up a
run this process hosts in `run_task_registry`, reads the run's row under its
tenant, and calls `RunTaskRegistry.cancel` only when the row is cancelled. A
payload on its own never stops a run. Interactive turns enter the registry
through `spawn`; the worker enters each scheduled run through `track`.
Notifications aren't durable, so the lease heartbeat and the permission check
before each model request and tool call remain the fallback for a missed one.

Failed and cancelled turns retain the SDK's accumulated messages, including
partial responses and completed tool results. Approval continuations keep
their decision metadata and effective arguments. Unfinished tool calls receive
an interrupted return, including calls saved before approval suspension.
Eager user prompts and denied returns are written once.

Failure persistence uses a fresh tenant session after the execution task rolls
back. Transcript writes use part of the existing finalisation deadline. If a
write times out, its savepoint rolls back and the terminal transaction queues
`agent_runs.persist_interrupted_history`. The job retains the originating
workspace, actor, and invocation; it cannot replace the verdict or replay tools.
An invocation marker makes retries and competing finalisers idempotent.
If query cancellation invalidates the history transaction, settlement opens a
fresh session to queue the snapshot within the same overall deadline.

Retry payloads have a four MiB limit, including messages and approval metadata.
Oversized histories retain the latest messages that fit, with an omitted-message
count in run metadata. Process shutdown retains committed checkpoints without
writing its in-flight suffix. A process crash loses only work after the latest
checkpoint.

An invocation-local message index excludes checkpointed rows from success,
suspension, failure, cancellation, and retry-job writes. Eager prompts and denied
returns retain their existing de-duplication. Approval decisions accompany
checkpointed returns. Suspension stages `write_file` content once and replaces
the checkpointed call arguments in place with the staged reference. Checkpoints
update run-row usage through `usage_snapshot`. Failure and cancellation use the
same snapshot conversion on the metering accumulator to save final token,
request, and tool-call totals, including work after the last checkpoint.
Run-row totals remain cumulative across approval continuations; ledger events
retain each invocation's own usage. Settlement records usage even when another
actor has already settled the run, without replacing that terminal verdict.
A stale execution owner can record its ledger event but cannot overwrite the
replacement owner's run-row totals. Without a metering context, settlement
preserves the saved usage.

Suspension has two steps. The first stages `write_file` content, saves
messages and usage, and commits `awaiting_approval` with its approval state.
The second announces the approval events and the final `run.status` and
`done`. A failure in the announce step is logged and the final events are still
sent from the saved row. A failure, timeout, or process shutdown that escapes
after the commit reaches failure settlement, which leaves an `awaiting_approval`
target unchanged; only a person's decision, a person's cancel, or the approval
expiry sweep moves it on. `execute_run` then returns the waiting run instead of
raising. A person's cancel still cancels the waiting run.

Each invocation wraps its sink in `InvocationSink`, which drops every event
after the first `done`. A cancel or failure that arrives after the final events
were sent can't send a second terminal pair.

### Stop reasons and logs

`public_run_error` in `runtime/execute/errors.py` maps an exception to the code
and message that the stream sends and the run row saves, so both survive a
refresh. A `checkpoint_node` timeout is `agent_checkpoint_timeout`; other hook
timeouts keep their own classification. A failure with no specific reason is
`agent_run_failed`, and its message quotes the run ID as a support reference.
Nothing retries automatically after a failure.

`transition_run_status` logs one `Agent run outcome` record when a run reaches a
final status, whoever settles it. A failed run logs an error, or a warning when
a rule or a person ended it: an expired approval, a usage limit, a stopped
parent, or a requested stop. Other final statuses log an info record. It carries the run, parent run, conversation, and workspace IDs, the
reason code, the elapsed time, and the run deadline, plus the trace ID when a
request or worker settles the run. A failed run adds `failure_stage`, which is
`outside_execution` when a sweep, a request, or a parent run settled it. An
execution failure also adds the exception type and the code location of each
exception in its chain, root cause first, without any exception text. A
checkpoint failure also adds `checkpoint_step`, the time each step took, the checkpoint deadline,
and the attachment count and bytes. Workers log a failure only when settlement
didn't, which includes a failure before the run starts.

A failed message read appears in the request log as `Request failed`. A
response that the hosting platform rejects after the API sends it isn't logged
by the API, so check the platform's request logs for those.

Never add exception text to these records. It can quote prompts, file contents,
signed URLs, or credentials.

Persistence precedes final stream events. A closed or detached stream does
not prevent settlement. Exhausted accounting persistence produces bounded
operational evidence containing the run, invocation, provider, model, and
usage counters. Total
database failure can leave accounting incomplete and does not trigger effect
replay.

## Shared approval reads

A root suspension persists its approval revision before emitting approval
leaves. REST reloads, stream events, and the pending approvals list derive
those leaves from the same actor-scoped graph. Child runs retain their own
suspension batches, and their approvals appear through the root conversation.
Missing or terminal child references cannot become ordinary delegation
approval cards.

## Durable approval continuation

The root resume operation validates the current graph revision, exact leaf
coverage, and effective arguments under root-first family locks. It persists a
bounded, versioned `approval_continuation` reservation, marks the run running,
and reserves its execution owner in one transaction before starting work.
The reservation references existing child batches instead of copying their
message histories or interpreter snapshots. Its serialised size is limited to
four MiB, using the shared proposal bound.

Only that owner can start the continuation. Children are claimed when the
parent reaches their delegation calls. Identical repeated submissions return
`approval_already_reserved`; different decisions return
`approval_decisions_conflict`. Both responses refresh the client reads without
retrying the approval POST. Fresh suspension replaces the reservation and
installs a fresh batch.

Resume checks the process task registry under the family lock before it
reserves anything. If the task that parked the run is still finishing, the
request returns `agent_run_still_finishing` and the run stays
`awaiting_approval` with its original deadline. Only this path spawns a root
resume and the reservation excludes a second one, so the spawn after the
commit can't collide. Any other handoff failure after the commit leaves the
reservation for the sweep or the lease reaper.

Every resume stream ends with `done`. When the worker returns without one
(the continuation was already started, or setup failed before execution), it
reads the saved run: a settled or parked run gets its final events, and a run
still `running` gets `done` with `agent_run_resume_already_handled`, or
`agent_run_resume_failed` when this worker raised (the lease reaper settles
that run). A history that no longer matches its approval snapshot is one such
failure: the worker checks it when it claims the continuation, after the
reservation is committed, so the request itself doesn't return a conflict.

Resume and the expiry sweep apply the same earliest pending family deadline.
The sweep also settles a running root whose reservation outlived its owner
(lease gone or past the maximum run duration), even when no child is waiting,
so a stuck reservation doesn't wait for the lease reaper.
An unexpired reservation protects its referenced queued children from separate
approval expiry. Execution lease loss, cancellation, or an uncertain effect
still stops the family. `agent_run_resume_requires_recovery` maps to the
existing blocked outcome and retains safe recovery evidence before cleanup.
This includes at most 25 completed or uncertain actions, a truncation marker,
and specialist conversation references. It contains no executable snapshots,
raw arguments, or provider payloads. An action whose integration write
recorded checkpoints carries the latest provider IDs per item (at most 25),
and any external write with no terminal audit row counts as uncertain.
Settlement also builds this evidence for a family with no reservation when
one of the runs it settles has an open external write, or when the bounded
window of 100 write rows fills up. An auto-approved write left open by an
abandoned or lease-lost run then becomes `agent_run_resume_requires_recovery`
and a cancelled run keeps the evidence; with no open write, settlement leaves
`completion_json` unset as before. Accepted continuations are not replayed
automatically after a process failure.

The reservation stays on the root until the run settles, so every failure in
that window retains the evidence, but only some failures become recovery.
Settlement rewrites a root failure to `agent_run_resume_requires_recovery`
when the failure is an interruption (abandonment, lease loss, shutdown,
duration expiry, parent termination, or an explicit recovery error) or when the
evidence still lists an uncertain action, an unavailable specialist, or a
truncated list. An ordinary failure after every approved effect has a completed
or denied audit record keeps its own error code and error outcome, with the
completed actions attached under `completion_json.recovery`. A provider
rejection inside a later tool call never reaches settlement at all; dispatch
returns it to the model as a retry (see tool dispatch).

Cancellation retains this action evidence while keeping the cancelled outcome.
Accepted denials do not appear as uncertain actions. If a specialist settles
first, its safe evidence remains available when the root subsequently stops.
Standalone workflow recovery retains the existing Code Mode failure contract.
If delegation permission or depth is revoked while approval is pending, the
accepted continuation stops before another model request or specialist action.


## Archive and delete conversations

In **Conversations**, open a chat's actions menu and click **Archive**. To
find it again, select **Archived**, then open the chat or click **Restore** in
its menu. The same menu is in the chat header. In the sidebar, right-click a
chat, press and hold it on a touchscreen, or focus it and press **Shift+F10**.

`PUT /conversations/{id}/archive` takes an `archived` boolean. The owner's
lists and unread count exclude archived chats; `scope=archived` lists them.
When the owner sends a message in an archived chat, the turn restores it. A
run waiting for approval still appears in **Needs your attention**. Other
members keep their existing shared access.

**Delete** asks for confirmation. `DELETE /conversations/{id}` removes the
owner's chat from everyone's normal access and retains the stored data.
Finish or stop any active run before deleting a chat.

## Personal conversation pins

In the sidebar, hold the pointer over a chat or focus it with the keyboard,
then click the pin. **Pin** and **Unpin** are also in every chat's actions
menu. The **Pinned** section appears above recent chats. A shared chat can
appear there even when the workspace keeps conversations private by default.

`PUT /conversations/{id}/pin` takes a `pinned` boolean. Each pin belongs to
one member in one workspace. `scope=pinned` checks access before pagination
and uses the usual owner or viewer projection. Archiving hides the owner's
pin until they restore the chat. When sharing stops or the owner deletes
the chat, viewers lose the shortcut on refresh.

## Workspace chat sharing

Chats default to private unless the team workspace enables
`conversations_shared_by_default`. Direct and scheduled creation apply that
setting through the same helper; delegated children stay private. Existing
chats keep their visibility when the setting changes.
Owners can share team-workspace root chats through
`PUT /conversations/{id}/sharing`. `scope=workspace_shared` selects shared
conversation discovery; `scope=all` combines own and shared root chats using
the appropriate projection per owner. The omitted scope remains owner-only.
Detail and message responses distinguish owner and viewer access. Viewer responses omit
execution state and expose server-derived sharing and reply capabilities.
Owner creation and title-update stream events, detail and list reads, and
mark-read responses derive capabilities from the same ownership and workspace
membership rules. Older payloads without capabilities retain safe defaults.

The viewer mounts before owner recovery and passes filtered saved messages to
the ordinary transcript and tool components in read-only mode. It has no
approval controls or message composer. It does not mark the owner's chat read or use active-run, approval,
context, or model-catalogue reads. Saved updates appear on refresh, focus, and
reconnect. Shared links use immutable workspace IDs and resolve membership
before conversation prefetch. See the [sharing decision](../architecture/workspace-chat-sharing.md).


Shared discovery uses workspace-scoped pages with **Previous** and **Next**
controls. The viewer first loads a bounded page of recent saved messages.
**Load earlier messages** retrieves earlier pages, including pages whose
display content is hidden. An earlier-page failure retains the visible
transcript and provides **Retry earlier messages**. Refresh updates the loaded
pages. Legacy conversation links redirect viewers to the canonical shared page,
which uses the ordinary detail query and one paginated message query. Confirmed
access loss clears viewer detail and every loaded page. Observed queries keep
empty terminal values to prevent rerender fetch loops. Network failures retain
saved content with a refresh error notice.
