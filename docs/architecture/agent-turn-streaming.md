# Agent turn streaming and disconnect-safe persistence

This document explains how interactive agent turns stream to the client and
remain durable after the client disconnects. The implementation lives in
`services/conversations/create_turn_stream.py`,
`services/agents/runtime/worker.py`, and
`services/agents/runtime/execute_run.py`.

## Required guarantees

1. **UI streaming.** The client receives assistant text, tool calls, and run status
   live over SSE while a turn runs.
2. **Disconnected thread persistence.** If the client disconnects during a turn, the turn
   keeps running server-side and its result is persisted in full.
3. **Recovery after refresh.** On reload, the client restores the turn by
   reading persisted state from the database, and resumes a "working" indicator if
   a run is still in flight.

## Explicit non-goal

**Live token replay on refresh.** A refreshed client is not reattached to the
in-flight token stream. The client recovers from the database instead of using
a shared event bus. During an active turn, a refreshed client shows the last
persisted state and a "working" indicator. It fetches the complete reply after
the worker finishes. Tokens produced after the last persisted state aren't
replayed individually.

Live resumption requires an addressable event buffer for each run, such as
Redis Streams or Postgres `LISTEN/NOTIFY`, and a `GET` resume route. The
database recovery design remains compatible with that addition. Live
resumption is outside the implemented scope.

## Architecture

### Data flow for one turn

1. `POST /conversations/{id}/turns` validates the request and the one-active-run
   guard, creates a `pending` `agent_run`, and **commits it** (the run row must be
   durable before streaming so a refresh can find it).
2. The route constructs a `StreamSink`, registers a **detached worker task** that
   runs `execute_run(...)` with the sink, and returns a `StreamingResponse` that
   drains the sink as SSE.
3. The worker owns its **own** `AsyncSession` for the full turn, independent of the
   request. It runs `execute_run` to completion; `execute_run` owns the run
   lifecycle commits for running, terminal success, and terminal failure state.
4. The response generator forwards sink events until `done`, `close`, or a
   client disconnect. A disconnect stops only the drain. The worker continues
   through completion and persistence.
5. On refresh, the client reads persisted messages and active-run status to
   recover its state.

### Transaction and session ownership

The request-scoped session dependency (`core/database.py:get_async_db_session`)
commits in its `else` or `finally` block after the handler returns. With a
`StreamingResponse` the handler returns immediately and the body runs afterward, so
that dependency no longer brackets the work. It also gets torn down when the
connection drops — exactly when the worker must keep running. Therefore:

- **The worker creates and closes its own session** via
  `get_async_db_session_factory()`. It doesn't use the request session for turn work.
- Only the worker task touches that session. The sink drain is pure queue reads, so
  there is no cross-task use of one `AsyncSession`.

This composes with the `execute_run` contract:

- **Success** commits final messages, usage, and terminal run status inside
  `execute_run`.
- **Failure** settles the run as failed with `settle_run_family` and commits inside `execute_run` before
  re-raising. It then emits terminal stream events (`run.status`, `error`, and `done`).
  the worker rolls back any residual state and logs.
- **One terminal pair** per invocation: `InvocationSink` drops every event after
  the first `done`, so a late cancel or failure can't send a second one.
- **Every message ends.** Before `run.status`, `error`, or `done`,
  `InvocationSink` sends `message.end` for each message still open, so a
  cancel or failure mid-message doesn't leave it streaming. It drops a
  `message.end` for a message that isn't open. When the model starts a new
  part at the index of an open message, the translator ends the old message
  first.
- **One allowed exception:** `conversation.updated`, carrying the generated
  title of a new conversation, may follow `done`. The first turn's stream
  stays open briefly after `done` to carry it. No other event follows `done`.

### Background task registry

A module-level singleton (`services/agents/runtime/run_manager.py`) owns
in-flight workers. `asyncio` holds only weak references to tasks, so without
this a detached turn could be garbage-collected when its spawning request ends.
It creates each task with a strong reference keyed by `run_id`, removes it on
completion via a done-callback that logs any exception, and exposes a
`drain(timeout)` used at `lifespan` shutdown — before `close_db_connections()` —
so a normal deploy lets in-flight turns commit instead of orphaning them.

### Concurrency guard

Before creating a run, the route rejects the request if the conversation already
has a non-terminal `agent_run`. This prevents concurrent detached workers racing
on `ConversationMessage.sequence`, and doubles as the "is a turn active?" signal
that drives refresh-resume. The rejection is a structured 409 carrying the
active `run_id` so the client can attach its heal loop to it.

## Routes

### `POST /conversations/{conversation_id}/turns`

- Body: `user_prompt`, optional `client_message_id` (idempotency; backed by the
  `conversation_messages` unique partial index).
- Validates scope, applies the active-run guard, creates + commits the `pending`
  run.
- Spawns the detached worker and returns
  `StreamingResponse(media_type="text/event-stream")` draining a `StreamSink`.
- The **first** emitted event is `run.status` carrying `run_id` so a
  reconnecting client knows what to poll.
- The POST body means the browser cannot use native `EventSource`; the client
  uses `fetch` + `ReadableStream`.

### Read state after a refresh

- Persisted transcript: `GET /conversations/{id}/messages`.
- Active-run status: the conversation payload exposes whether a non-terminal
  `agent_run` exists and its `run_id`/`status`.

On mount the client loads messages; if an active run exists, it shows the
working state and re-fetches with backoff until the run goes terminal.

### `POST /agent-runs/{run_id}/cancel`

Cancellation is an explicit stop, distinct from a disconnect. It is
cooperative: the worker is signalled to stop and meaningful partial output is
persisted instead of discarded. One implementation constraint shapes this flow:
`asyncio.CancelledError` is a `BaseException`, not an `Exception`, so it does
not flow through `execute_run`'s failure path — cancellation is recorded
deliberately.

The process that serves the cancel request often doesn't host the run. A
Postgres notification sent when the cancel commits stops the run in whichever
API or worker process hosts it, and the lease heartbeat remains the fallback.
See [agent runs](../implementation/agent-runs.md) for the mechanism.

## Disconnect semantics

- A client disconnect cancels the `StreamingResponse` generator and stops the
  drain. It doesn't cancel the worker task.
- The worker completes `execute_run`, persists messages + usage + terminal status,
  and commits. The sink continues accepting unread `emit` calls. The events are
  discarded when the task ends.
- `StreamSink.emit` is **non-blocking** for the producer. A blocked producer
  can let a disconnected client stall a turn that must complete, so backpressure is
  deliberately not applied here.

## Slow readers

A client that reads slower than the agent writes fills the sink's queue.
Past 5,000 queued events, `StreamSink` drops `message.delta` events and still
queues every other event, so `tool.*`, `run.status`, `error`, and `done`
arrive. Once a message loses a delta it loses the rest, so its live text is
a shorter prefix, never text with a gap. The saved transcript has the full
text. Past a further 500 events, the sink queues an `error` with code
`stream_overflowed` and ends the stream. The client then recovers from the
saved transcript, as it does after any stream error.

## Crash and restart durability

A detached worker lives in one process's memory. A hard stop can result from a
crash, out-of-memory (OOM) termination, `SIGKILL`, a deployment without graceful
drain, or host failure. Without recovery, its run remains non-terminal and the
client continues polling. The recovery mechanism prevents that state and
mirrors the scheduled path, which survives dead workers via a lease
(`agent_schedule_runs.claim_expires_at`, reaped lazily at claim time).
Interactive `agent_runs` carries the analogous lease and reaps the same way.

### Execution ownership and recovery

Admission claims one opaque UUID invocation owner under a row lock. The queue,
worker, runtime, and usage settlement carry that identity. Each specialist has
its own invocation and the controlling root's identity and deadline.

The continuation deadline includes queue time and active execution. Approval
waiting is excluded: reservation restarts the clock once, before worker entry.
The local monotonic deadline interrupts a stalled provider call without waiting
for a browser read or database sweep. Finalisation has a separate bounded window.
Shutdown cancels outstanding work and waits for bounded settlement.

### Schema and heartbeat

`agent_runs.owner_instance_id` stores the invocation UUID in the existing
nullable string column. `lease_expires_at` records permission to continue.
Renewal uses a separate short-lived tenant session and matches the run,
workspace, actor, owner, live status, and unexpired lease. It cannot claim a run
or revive an expired lease. The lease-expiry partial index covers live rows.

The heartbeat retries database failures only until the last confirmed lease
deadline. Before each model request and tool call, a fresh read must confirm
own permission and a live controlling root. A failed read cannot authorise the
next effect. An external request already accepted may still complete after
local cancellation.

The local phases are queued, executing, finalising, and released. During own
finalisation, a committed completion or approval suspension does not cause the
heartbeat to cancel the invocation. A replacement owner still revokes it.

### Family settlement and reaping

Cancellation, failure, completion, and recovery lock the root before children
in deterministic ID order. Child creation and approval claims use the same
order and recheck the root before proceeding. Family settlement follows
`parent_run_id`, preserves terminal children, and queues staged-content cleanup
before clearing suspension metadata.

The first terminal verdict survives competing finalisers. A root cannot report
successful completion while a child remains live or awaits approval. It settles
the family and reports blocked recovery instead.

`reap_abandoned_runs` backs lazy active-run reads, scheduled reconciliation, and
the recurring `agent_runs.sweep_abandoned` job. Startup ensures a pending sweep.
The job schedules its successor using the generic queue's deduplication and retry
contracts, so recovery also reaches unobserved runs. Each candidate is checked
again after family locks are acquired. Expired leases and continuation deadlines
produce `run_abandoned` failures without replacing an existing terminal verdict.

### Settings

`AGENT_RUN_LEASE_TTL_SECONDS`, `AGENT_RUN_HEARTBEAT_INTERVAL_SECONDS`,
`AGENT_RUN_MAX_DURATION_SECONDS`, `AGENT_RUN_REAPER_INTERVAL_SECONDS`, and
`AGENT_RUN_PENDING_GRACE_SECONDS` in `core/settings/agents.py`. Settings
validation keeps the heartbeat interval below the lease TTL.

## Frontend recovery loop

The [frontend recovery contract](../implementation/agent-runs.md#frontend-stream-and-recovery)
defines coordinated reads, bounded retries, approval freshness, and tab recovery.
The implementation uses the following behaviour:

- After error/stop/disconnect, poll persisted messages with backoff and swap the
  saved server transcript into local state once it lands.
- On mount with an active run, show "working" and poll until terminal, then load
  the final transcript.
- Consume the owned event contract (`run.status`, `message.start|delta|end`,
  `tool.call|result`, `error`, `done`) documented in
  `docs/architecture/agent-runtime.md`.

## Test coverage

- **Successful streamed turn** (route-level, `TestModel`): ordered SSE events
  (`run.status` first, deltas present, `run.status`+`done` last), persisted
  messages, terminal `completed` run.
- **Disconnect mid-turn**: break the response iteration early; the worker still
  completes, the run ends `completed`, and messages persist.
- **Model/build failure**: `run.status failed`, `error`, and terminal `done`
  SSE events plus a durable `failed` run.
- **Active-run guard**: a second turn on a conversation with an in-flight run is
  rejected with the active `run_id`.
- **Task registry**: spawned tasks are strongly referenced, removed on
  completion, and `drain()` awaits them.
- **Reaper logic**: stale-lease, graceless-pending, and past-deadline runs are
  failed with `error_code = "run_abandoned"`; fresh runs with live leases are
  untouched. Covers single-run and batch scope.
- **Lazy on-read reaping**: with a `running` run whose lease has expired, the
  active-run status read reports it terminal (the heal loop cannot spin) and a
  new turn is admitted (the guard reaped it first).
- **Startup sweep**: a non-terminal run with an expired lease left by a prior
  process is failed on the first sweep after boot.
- **Heartbeat isolation**: the ticker renews the lease without committing the
  turn's in-progress (flushed, uncommitted) state.
- **Reaper/worker race**: failing an already-`completed` run is a no-op;
  completing an already-reaped run does not crash the worker.
