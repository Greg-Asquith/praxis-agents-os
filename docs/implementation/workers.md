# Background workers

Read this before changing job admission, leases, drain mode, or shutdown.
Worker entry points live under `apps/api/workers/`.

## Which process runs a job

The `jobs` table is the only queue. Two processes claim from it:

| Process | Kinds it claims | When it looks |
|---|---|---|
| The worker | Every kind | On each poll or scheduled start |
| The API's job lane (`workers/prompt_jobs.py`) | Kinds registered with `prompt=True` | At startup, when a prompt job commits, after each finished job, and every 15 seconds |

A deployment can run the worker on a schedule, so a job that only the worker
claims can wait for its next start. When you add a kind, decide whether a person
waits for its result:

- If a person waits, pass `prompt=True` to `@job_handler`.
- If the job can also run for minutes, add `long_running=True`. The lane then
  leaves one slot free of long-running kinds, so a mail merge and a folder
  import together can't hold up an upload.
  With `JOBS_API_CONCURRENCY=1` there is no slot to spare.
- If no one waits, as with sweeps, clean-up, and reconciliation, leave the
  default.

| Work | Prompt kinds | Long-running |
|---|---|---|
| Files | `files.extract`, `files.extract_platform`, `video.probe` | No |
| Knowledge Base pages | `kb.ingest_document`, `kb.embed_chunks`, `kb.platform_ingest_document`, `kb.platform_embed_chunks` | No |
| Folder imports | `kb.import_integration_container` | Yes |
| Brand guides | `brand_kits.extract` | Yes |
| Integrations | `integrations.discover_resources`, `integrations.sync_table_schemas`, `integrations.process_event` | Yes |
| Mail merges | `mail_merge.send` | Yes |
| Memories and history | `memory.embed`, `agent_runs.persist_interrupted_history` | No |

A scheduled pass can queue a prompt kind too, such as the regular check of a
synced folder. Pass `priority=BACKGROUND_JOB_PRIORITY` there, so the job runs
after those a person waits for. A handler that queues a follow-up job passes
its own job's priority on, so a scheduled refresh's ingestion, embedding, and
schema sync stay behind a person's work too.

A prompt handler runs beside requests and agent turns, so follow these rules:

- **Hold no database connection while you wait** for a model, a provider, or
  another service. Commit before the wait, then lock and check the row again
  before you write. `integrations.process_event` is the exception: it keeps its
  row locks through the provider call so that two deliveries can't both act. It
  uses one connection for at most `INTEGRATIONS_EVENT_PROCESS_TIMEOUT_SECONDS`.
- **Be safe to stop at any point.** A deploy stops the API more often than the
  worker. Don't record a cancelled handler as a failure: the lane returns the job
  to the queue.
- **Keep large inputs out of memory.** Use a signed URL, a stream, or a document
  worker.

`enqueue_job` sends a `job_ready` Postgres notification in the caller's
transaction when a prompt job is due. The notification only tells the API to
look; if it is lost, the 15-second look finds the job. The same look finds
retries, deferrals, and jobs queued for later. The worker stays the fallback for
prompt jobs when no API instance is up, and only the worker reclaims expired
leases.

`JOBS_API_CONCURRENCY` sets how many jobs one API process runs at once. The
default is 2, and 0 leaves every job to the worker. The
[database reference](database.md) lists its pool limits.

On shutdown the lane stops claiming, cancels its running handlers, and returns
each job to `pending` with its attempt given back, so another process can take it
at once. A handler that doesn't stop within 5 seconds keeps its lease until it
expires.

The server waits for open connections before it runs application shutdown. The
production image sets `--timeout-graceful-shutdown 2`, so a response stream can't
use up the 10 seconds Cloud Run allows. A request still open after 2 seconds is
cut off. An agent turn keeps running after its stream closes, for as long as
`AGENT_RUN_SHUTDOWN_DRAIN_SECONDS` allows.

The "Generic job completed" log records `claimed_by` and `queued_seconds`. An
API claim starts with `api:`.

## Execution and ownership

The worker process (`python -m workers.main`) supervises the scheduled-agent
runner (croniter schedules, TTL leases with heartbeats, terminal failure states)
and the generic jobs runner over the SKIP-LOCKED `jobs` table. `WORKER_MODE=forever` is the local/service
default; `WORKER_MODE=drain` runs both queues to empty without polling sleeps
and exits 0 when drained or when `WORKER_DRAIN_MAX_SECONDS` requests a clean
stop. Both queues share `WORKER_MAX_CONCURRENT_RUNS` execution slots.

Each claim of a generic job writes a fresh `jobs.lease_token`. Renewal,
success, and failure match the job ID, `running` status, and that token, so
an attempt that lost its lease can't renew, finish, or fail a later attempt,
even one claimed by the same process. `locked_by` (`host:pid`, or
`api:host:pid` for the API's job lane) is kept only
for diagnostics. Renewal also requires the lease to be unexpired. The
heartbeat cancels the handler when renewal reports a newer attempt, or when
renewal keeps failing until the lease expires. A handler cancelled for lease
loss rolls back its open transaction and doesn't finalise the job; the stale
reclaim pass retries it. Handlers that commit intermediate work or call
external systems must remain idempotent because cancellation can't undo
completed effects. Job statuses are `pending`, `running`, `succeeded`, and
`failed`.

`enqueue_job` dedupes on workspace, concurrency user, kind, subject, and
content hash, against `pending` jobs only (`uq_jobs_pending`). A matching
enqueue while a job runs queues one `pending` follow-up, and later matches
merge into that follow-up. The claim skips a pending job while a running job
shares its key, so the follow-up runs after the attempt it follows, never
beside it. A failed attempt that would retry while a follow-up is pending
closes as `failed` with `superseded` and without running the failure hook,
because the follow-up repeats the work. Handlers must be safe to run twice in a row.

A handler can end an attempt two other ways. `JobFailedError`
(`services/jobs/domain.py`) fails the job at once, without its remaining
attempts, and still runs `on_final_failure`; raise it when retrying can't
help. `JobDeferredError` returns the job to `pending` after its
`delay_seconds`, gives back the attempt it used, and records `deferred` as
the last error; raise it when the job is waiting on other work, as Knowledge
Base ingestion waits for a file's extraction. A deferred job with a pending
follow-up closes as `superseded` instead. Raise either before committing
anything the attempt shouldn't keep, because the runner rolls back the
handler's session first.

A handler can register `on_final_failure`. `finalize_job_failure` runs it in
the transaction that fails the job for good, in a savepoint, whether the last
attempt raised, timed out, or lost its lease. File extraction and the video
probe use it to mark the current revision's File `error`. The jobs system
sends no notification when a job fails: a handler that must tell someone
sends its own, in plain language, from this hook.
Each admission reserves a shared
execution slot before claiming one row, so shutdown cannot strand claimed work
behind the concurrency bound. The supervisor repeats both runners until they
complete one jointly idle validation round. When the drain budget expires,
waiting admissions stop before claiming and admitted work finishes within the
platform task timeout. Ordinary service shutdown still bounds each in-flight
pass with its runner-specific grace setting. Generic jobs use mutually
exclusive workspace or user
concurrency ownership; authenticated work must use one of those buckets,
while `NULL` ownership is reserved for system work. Queue new background work
as jobs rather than inventing ad-hoc task mechanisms.

Abandoned agent executions use the recurring `agent_runs.sweep_abandoned` job.
Startup ensures a pending or running sweep, and each successful sweep queues
its successor after `AGENT_RUN_REAPER_INTERVAL_SECONDS`, which defaults to 30.
The job and lazy conversation recovery call the same root-first family service.
Local execution deadlines also stop healthy-heartbeat runs without a reader
or recovery job.

Paid video calls a finished run left open use the recurring system job
`media_generations.sweep_open`, which queues its successor after 5 minutes.
Each pass queues a workspace-owned `media_generations.settle` job per open
record, which saves or fails it under the workspace's tenant context; see
[video tools](video-tools.md#generation).

Agent execution owns its heartbeat through bounded finalisation. A committed
completion or approval suspension does not interrupt its own finaliser.
Shutdown failures remain distinct from human cancellation, and scheduled-run
settlement uses a bounded cleanup path.

The worker registers each scheduled run it executes with `run_task_registry`
and holds a notification listener, so a person's cancel from the API stops
the run within about a second instead of at the next heartbeat. See
[agent runs](agent-runs.md) for the mechanism.

## Learning from conversations

Startup ensures the system job
`memory.dream_schedule`, which queues its successor after
`MEMORY_DREAM_INTERVAL_SECONDS`. Each pass fails any run that made no
progress for a whole interval, then creates a `memory_dream_runs` row and a
workspace-owned `memory.dream` job for each workspace that is due and has
`memory_learning_enabled` on. That job
runs under the workspace's tenant context and advances the run by one status
(`collecting`, `extracting`, then `consolidating`, which applies and
completes in the same transaction). Its hash is the run and status, and a
job whose status no longer matches the run changes nothing, so a repeat
writes nothing twice. A job that fails for good marks its run `failed`, and
so does the next step after the workspace switch goes off.

When the dream model has a batch API, `extracting` and `consolidating` each
submit one provider batch, store its handle in `batch_handles`, and end the
job. A follow-up job with the same hash checks the batch at `run_after`,
from 2 minutes doubling to every 30 minutes, which keeps both under the
shortest interval. Each check writes the run, so a waiting run is never
taken for stalled. No job holds a lease while a provider works. A batch still
open 25 hours after submission is cancelled and its run fails
(`batch_deadline`). Turning the workspace switch off cancels the batch the
run is waiting on.

## Mail merge sending

`mail_merge.send` sends an approved merge's emails from the sender's own
mailbox, so a retry could email someone twice. It is workspace-owned, deduplicated by merge, and sends at most 25 emails or
runs about 8 minutes before it queues the next chunk with `run_after`. Its
handler timeout is 10 minutes and it has three attempts.

It is safe to run twice because no email is sent without proof:

- Each email goes through a provider draft whose IDs are committed before
  the send request, and its row is marked `sending` first.
- A later attempt, after a crash, timeout, or lost lease, reconciles every
  `sending` row from those IDs before it sends anything. A draft still
  waiting is sent again; one the provider can't account for becomes
  `unverified` and is never resent.
- Before each send it checks the lease, the merge status, the sender's
  membership, the sending budget, and the Do Not Email guard, under the
  merge's row lock.

`on_final_failure` stops the merge and marks rows caught mid-send
`unverified`. See [Mail merge](mail-merge.md).

## Platform File maintenance

Platform File extraction uses the actor-owned `files.extract_platform` kind.
It checks the initiating user's active super-admin authority and opens explicit
maintenance transactions for platform subjects. Conversion runs outside the
write transaction, followed by a locked version and lifecycle recheck.

Startup also ensures `platform.files.sweep_deleted` and
`platform.files.sweep_uploads`. These system jobs require an unowned maintenance
session and retain failed deletions for retry. Each pass handles at most 100
revisions or 100 upload grants. Workspace retention jobs exclude platform rows.
See the [storage reference](storage-and-files.md#platform-upload-and-maintenance-services)
for upload, extraction, and retention boundaries.

## Platform Knowledge processing

`kb.platform_ingest_document` and `kb.platform_embed_chunks` use the initiating
super admin's concurrency ownership. They reject workspace-owned, unowned, and
malformed jobs before deliberate maintenance access. Each attempt rechecks the
active actor and the document's expected ingestion version. Provider calls run
outside document transactions; locked rechecks discard stale results after an
edit, withdrawal, or deletion. Successful processing never publishes content.
Retries retain the existing job leases and bounded attempts. See the
[Knowledge source reference](knowledge-sources.md#platform-authoring-and-ingestion)
for publication and pinned File retention.

## Platform Artifact maintenance

Startup ensures the unowned `platform.artifacts.sweep_deleted` job. Each pass
purges at most 100 expired platform revisions and their copy stages, removing
restored versions before their sources. It shares the private File retention
period and sweep interval. Failed deletions retain database ownership for retry.

Edit and restore requests independently reserve one
`platform.artifacts.cleanup_object` system job before writing bytes. After a
five-minute grace period, the handler locks the parent, waits for its transaction
to finish, and removes the object only if its revision did not commit. A lost
commit response cannot make the cleanup remove committed content. Both job kinds
require explicit maintenance access and reject workspace or user concurrency
ownership before storage work.

Failed orphan-cleanup jobs remain outside ordinary terminal-job
retention. Their payload retains the object identity after automatic retries are
exhausted. Successful cleanup jobs follow normal job retention.

Workspace Artifact copies reserve their immutable destination through
`artifacts.cleanup_copy`. The workspace-owned job waits five minutes before
checking whether the exact local revision committed. It deletes only missing
revision output and the deterministic copy stage. Copy saves hold the pending
job row through commit, so cleanup cannot race the destination write. Failed
cleanup jobs stay outside terminal retention.
