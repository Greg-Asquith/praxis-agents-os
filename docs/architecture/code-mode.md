# Code Mode orchestration

Status: **implemented end to end**. Every agent with at least one mounted
code-eligible tool also gets `run_code`, a peer tool that runs a short
model-authored Python script in a sandboxed interpreter. The script composes
the agent's already-authorized tools, which stay directly callable. Every
nested call still crosses the same authorization, approval, and audit path as
a direct call. The web app renders the script, its nested calls, and any
approval it waits on, live and on replay. This note describes how it works,
why it is shaped this way, and how to build on it.

## What code mode is

Without code mode, a multi-step data task uses one model request per tool
call. Every intermediate result travels through model context, which uses
tokens and can introduce transcription errors. Code mode lets the agent write
one short Python script that calls its available tools by name. A sandboxed
interpreter can fetch, filter, aggregate, and act while intermediate data stays
local. This design reduces model requests and token use. It also returns
computed values instead of transcribed values.

The architecture is a **composition surface, not an authority**. A script can
invoke only tools the agent could invoke directly, and every nested call
passes the same framework validation, workspace checks, role checks, envelope
policy, approval policy, output validation, bounding, usage accounting, and
audit path as a direct call. Code mode never aggregates or weakens per-call
decisions (see `governance.md` and `threat-model.md` §7).

`run_code` is the only way an agent runs code. There is no provider sandbox,
and no workspace file bytes leave the deployment to run code. A script has no
file access. It works with files by calling tools: `read_table` reads rows
from sheets, CSV files, and saved results; `read_workbook`,
`read_presentation`, and `read_word_document` read Office files; and the
`edit_*` and `create_*` document tools save a new revision or a new File.
Those tools parse bytes in a bounded worker process on the host
(`implementation/document-tools.md`). The script does the loops and maths
over the values they return and checks each edit's `readback`.

A table too large for a script to carry, such as a long ad report or an
uploaded CSV file, goes in a dataset instead. A dataset is a Parquet table
that belongs to the conversation. A report over 1 MiB that a script reads is
saved as one automatically, and the script can save others with `save_dataset`
or `load_dataset`. It then filters, totals, and joins it in SQL with
`query_datasets`, which runs in a DuckDB worker process on the host
(`implementation/datasets.md`).

## Enablement

Code mode is always on. There is no per-agent or workspace switch.
`run_code` is never a catalog row, so it cannot be selected, disabled, or
given a policy override. `build_runtime_tools`
(`services/agents/runtime/tools/registry.py`) stays the sole mounting
authority. It mounts `run_code` when at least one mounted tool is
`code_eligible`, which in practice is every agent, because the file tools are
eligible and always mounted.

## How a script executes

### 1. Direct calls and scripts are peers

After agent selection, workspace disables, and integration-context filtering,
every allowed tool mounts directly. Code-eligible tools also go into the
per-run toolset that `run_code` closes over
(`tools/code_mode.py:build_run_code_tool`). A script calls a tool by its
direct name with the same keyword arguments as its JSON schema, so the model
learns one argument shape per tool.

The model chooses between the two paths. The `run_code` description
carries short, absolute rules:

- Call a tool directly for a single simple lookup whose full result you will
  read directly, or when you need to inspect a result before deciding the next
  step.
- Use `run_code` for three or more calls, loops over results, maths,
  comparisons, or any report or query whose rows you will filter, rank, group,
  total, or compare, even for a single report call.
- Do not wrap a single simple lookup in a script when no filtering, aggregation,
  or follow-up computation is needed.
- Search for a deferred tool before using it, directly or in a script, so
  you know its arguments.

The description lists the callable tool names in two groups: loaded tools and
deferred tools. A deferred tool's schema is visible only after tool search
reveals it, but a script can call any mounted code-eligible tool,
discovered or not. Calling a name outside the run's toolset raises a catchable
`NameError` that names the tool.

Code-eligible tools with a declared `output_model` send that model's JSON
schema as their return schema (`include_return_schema`), so the model knows
the shape a script receives. Anthropic and OpenAI receive it as text in the
tool description. A tool without an output model returns an undeclared shape.

Integration tools accept provider-native scoped references only. Their fixed
results are operation-specific typed dictionaries, so a script can pass a
created reference directly into a later tool without a discovery or report
call or a Praxis UUID. The server resolves each provider scope against the
active context at the nested dispatch boundary. Missing scopes fail closed.

Scripts learn argument shapes from the same JSON schemas as direct calls,
not from a second Python rendering. A model that writes a script before
searching for a deferred tool can guess its arguments. Nested argument
validation rejects the call with a catchable `RuntimeError` that names the
tool and the invalid fields, so the model can redraft. The
`workflow_arguments_*` and `workflow_selection_*` cases in
`evals/datasets/agent_behavior.yaml` measure argument errors and the choice
between direct calls and scripts on live models.

### 2. The script runs in a Monty sandbox

The bridge (`code_mode/bridge.py`) executes the script through a process-local
pool of `pydantic-monty` subprocess workers (`code_mode/executor.py`). The
interpreter receives **no ambient authority**: no OS handler, mount, network,
credentials, database, workspace filesystem, or third-party imports. Its only
external functions are that run's mounted eligible tools.
Environment and filesystem access fail; network modules are not importable.
Scripts can read the worker's UTC clock and draw random values. Sleeps return
immediately, so a script cannot hold a pool worker idle. The import allowlist
is a small stdlib subset (`asyncio`, `base64`, `binascii`, `bisect`,
`collections`, `copy`, `csv`, `dataclasses`, `datetime`, `decimal`, `fnmatch`,
`functools`, `hashlib`, `itertools`, `json`, `math`, `os`, `pathlib`, `random`,
`re`, `sys`, `time`, `typing`, `unicodedata`). The sandbox does support
classes, decorators, async code, `match` statements, and type-checked
signatures.

Wrapped tool implementations keep their ordinary host/network authority — the
sandbox limits model-authored control flow, not the host implementation of a
tool. Eligibility never grants authority; dispatch still enforces every call.

### 3. Nested calls go through the framework, not around it

For each awaited tool call, the bridge builds an inner Pydantic AI
`ToolManager` in the same shape as the framework's own per-step path,
synthesizes a nested `ToolCallPart` (with its own call id and the outer
`run_code` call as parent), and invokes `ToolManager.handle_call`. That
covers argument validation and coercion, defaults, custom validators, context
construction, timeouts, and approval resolution, and execution still reaches
the runtime `Hooks` capability and `dispatch_tool_execution` — which remains
authoritative for membership and role re-checks, envelopes, approvals, output
contracts, result bounds, and audit.

The bridge must never reproduce the tool-layer pipeline. Direct and nested
execution are required to be identical for effective arguments, validation,
context, timeouts, authorization, envelope decisions, hook reachability, and
handler execution. Only the outer presentation differs deliberately: nested
failures surface as catchable in-script exceptions (a `ToolDenied` becomes a
denial the script can handle), nested calls do not consume the agent's retry
budget, and approvals suspend the outer tool (below).

The complete trust chain is:

```text
model
  -> run_code (peer of the direct tools)
    -> Monty worker (no ambient OS, files, network, DB, or credentials)
      -> eligible tool function name
        -> inner Pydantic AI ToolManager
          -> Hooks capability
            -> dispatch_tool_execution
              -> membership + role + envelope + approval + output + audit
```

The sandbox does not replace dispatch policy or make prompt injection
harmless. Workspace isolation, exact tool authority, per-call approval, egress
classification, taint, bounds, and durable audit remain independent controls.

### 4. Nested calls are serial

The runtime protects one run-scoped SQLAlchemy `AsyncSession` with Pydantic
AI's sequential tool-execution mode, so at most one external call runs per
script. A script may use `asyncio.gather`, but its external tool calls execute
serially. The executor (`code_mode/executor.py`) queues each call when the
script makes it and starts it only when Monty waits on it, one at a time; the
bridge's dispatch lock is a second guard. No call starts while another is
running or after one has asked for approval, so suspension never cancels a
handler that has started. If a handler is cancelled after it started (a
timeout or a stopped run), the bridge records it in the executed-effects
ledger, because it may have acted, and recovery treats it as executed.
The token and composition benefit does not depend on parallelism; parallel
nested dispatch requires a session-isolation or per-tool-barrier design first.

### 5. One session per run execution

Each script continues the interpreter session the previous script in the same
run execution left behind, so variables, helpers, and imports carry over. The
session lives in process memory on `RuntimeDeps.code_mode_session`
(`CodeModeSession` in `code_mode/state.py`): the dumped session bytes and the
session's taint. It is never written to run metadata or sent to a client. A
script checks out a worker, loads the session, runs, dumps it, and returns the
worker, so no worker is held between scripts or while a model request runs.

A failed script keeps the values it assigned before the error, and its failed
result lists up to 50 names the next script can use. The names come from a
`sorted(locals())` feed with no external lookup, so listing them can't call a
tool. The session is dropped, and the model told, when:

- the dump exceeds `AGENT_CODE_MODE_SESSION_MAX_BYTES`. The result is wrapped
  as `{"result": ..., "note": ...}` to say so;
- a script hits the time or memory limit, because Monty gives no guarantees
  about the heap afterwards, or the worker stops;
- a script awaits a call an earlier script made but didn't await. That script
  fails and tells the model to call the tool again.

When a script's final value is over the result limit, the session keeps its
data, and the failure tells the model to return a smaller summary without
calling the tools again. `run_code(restart=true)` starts from an empty session.

The same `note` names any report call that stopped at a row limit, with up to
five of the accounts affected. Saving a report as a dataset never drops rows, so
it causes no note. A `query_datasets` result that left rows out gets its own
wording, because the dataset still holds them. The model sees a script's final value,
not the tool results, so a script that totals a report could otherwise drop its
`truncated` flag. The bridge reads the flag from each nested result, or from the
description of a saved dataset, and adds the note to successful and failed
results alike. Results with nothing to note keep their shape. Only tools
that declare `preview_list_path` are checked, because `read_file` and
`fetch_url` are also cut short when a script asks for one range of text.

The session is scoped to one execution of a run. A later turn, a delegated
child, and the execution that resumes a direct tool's approval build their own
`RuntimeDeps`, so each starts empty. No nested call is deduplicated or
replayed: the model decides what to reuse.

### 6. Everything is bounded

Every resource the sandbox and its boundary can consume has an explicit limit,
configured in `core/settings/code_mode.py` (`AGENT_CODE_MODE_*`):

| Bound                                                    | Setting (default)                                                                                                                                                                 |
| -------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Interpreter + cumulative wall-clock time                 | `AGENT_CODE_MODE_TIMEOUT_SECONDS` (300s), backstopped by `AGENT_CODE_MODE_REQUEST_TIMEOUT_SECONDS`, which replaces an unresponsive worker                                          |
| Interpreter memory / recursion depth                     | `AGENT_CODE_MODE_MEMORY_MAX_BYTES` (256 MiB) / `AGENT_CODE_MODE_MAX_RECURSION_DEPTH` (100)                                                                                        |
| Nested calls per script                                  | `AGENT_CODE_MODE_MAX_NESTED_CALLS` (100)                                                                                                                                           |
| Captured print output                                    | `AGENT_CODE_MODE_OUTPUT_MAX_CHARS` (8,000)                                                                                                                                        |
| Each value crossing the boundary                         | `AGENT_CODE_MODE_VALUE_MAX_BYTES` (12 MiB), the largest value the default interpreter memory holds: a script that totals report rows was measured at 15 to 18 times the rows' JSON size                        |
| Model-facing final result                                | `AGENT_CODE_MODE_RESULT_MAX_BYTES` (32 KiB) — intentionally much tighter than the boundary-value limit, so a script returns compact, decision-ready data rather than raw payloads |
| Suspended interpreter snapshot / durable resume artifact | `AGENT_CODE_MODE_SNAPSHOT_MAX_BYTES` (12 MiB) / `AGENT_CODE_MODE_STATE_MAX_BYTES` (17 MiB), cross-validated so a valid configuration can always fit                                 |
| Session kept between scripts                             | `AGENT_CODE_MODE_SESSION_MAX_BYTES` (8 MiB; 1,500 Meta Ads insight rows dump to about 2.5 MB), validated below the snapshot cap because a paused script's snapshot carries the session                                           |

Nested calls, time, and output limits apply to each script; only the session
carries over. Cumulative budgets survive approval suspension and resume. The bridge itself
rejects or converts over-budget and non-serializable boundary values — normal
dispatch deliberately preserves structured results, so free-text truncation is
not the interpreter boundary. Model/provider spend flows through the existing
usage accounting and AI-usage ledger unchanged.
One nested `classify` call accepts up to 500 items and issues sequential
helper-model requests in batches of at most 100. Each helper invocation records
its own usage event. Scripts stay inside the shared wall-clock and nested-call
budgets by using one bounded classifier call, not by looping over individual
items.

## Durable approvals

### Suspension and resume

When a nested call requires approval, the outer `run_code` tool suspends
through the existing deferred-tool machinery (`agent-runtime.md`). The bridge
captures the interpreter snapshot from the moment the script waited on that
call, before its result, and persists a bounded resume artifact in run
metadata (`code_mode_state`, built and validated by `code_mode/state.py`): the
snapshot, the Monty id of the waiting call, the calls the script had made but
that hadn't started (tool name and keyword arguments, or the boundary error
they would raise), the script, executed-call counts and consumed budget, the
nested trace so far, taint state, bounded print output, and an
executed-effects ledger (nested call id, tool name, effective-arguments
digest). Every other call the snapshot waits on is in that not-started list,
so resume settles the decision, runs the rest once, and neither repeats nor
loses an effect under `asyncio.gather`. The artifact is stamped with a state
version and the exact Monty version.

Postgres stays authoritative: run status, `approval_state`, audit events,
usage, and terminal evidence are the records of what happened. The snapshot is
only a resume artifact, accepted exclusively from the API's own database —
deserialized interpreter state is executable trusted input and must never be
accepted from a client or external store.

On resume, the executor restores the snapshot in a fresh worker (possibly a
different process, hours or days later), settles the pending call with the
decision, and continues driving the script. Approval can therefore outlive any
process — the reason the bridge is built on raw `pydantic-monty` and its
serializable interpreter snapshots rather than an in-process code-mode layer
that can only resolve approvals while the original process is alive. The
dependency is exact-pinned because serialized interpreter state carries no
cross-version compatibility guarantee; a Monty version bump is a
re-verification event, and a version-mismatched snapshot is refused rather
than loaded.

If the artifact cannot be restored (missing, corrupt, version-mismatched, or
over budget), recovery branches on what already ran:

- **Read-only prefix**: settle `run_code` with a structured model-visible
  failure so the model can redraft. Approvals, audits, and evidence stay
  intact.
- **Any completed effectful nested call**: fail closed to explicit operator
  recovery, listing the completed actions. Automatic redrafting is forbidden
  because a fresh script could repeat a side effect.

The snapshot carries the run's session, so no extra state is saved for it,
and `code_mode_state` carries its taint. When the resumed script completes,
its dump fills the resumed execution's empty session, so later scripts keep
earlier variables and taint. A sibling script that runs after another script
pauses uses the session from before the pause, and its changes end with the
execution. A direct tool's approval keeps no session: the resumed execution
starts empty and a script that reads an earlier name gets a catchable
`NameError`.

A run holds at most one suspended script. A second script that attempts to
suspend fails closed with a structured failure instead of overwriting the
first snapshot. If a suspension artifact exceeds its aggregate bound,
the runtime drops the earliest application-only presentation values first and
marks them `presentation_truncated`. If the artifact remains too large, the
runtime abandons the suspension.

### One nested call, one decision

The operator approves the familiar nested tool action and its effective
arguments; the Python script is collapsed context, not a consent artifact. One
decision authorizes exactly one nested tool-call ID once. Approval of call N
doesn't apply to call N+1 because the outer call resumed as approved. The
approval card uses the nested tool's server-declared presentation. It supports
the existing validated argument-override path. Denial resumes the script and
raises a catchable `PermissionError` whose framed message states that the action
did not run and includes the operator's reason when provided. It does not
silently abandon the script.

Because generic approval helpers can only see the outer message-history call,
the bridge/resume path owns nested pending and denied audit rows and denied
staged-content cleanup, each exactly once.

### Batch consent is one list-shaped call

Loops over write tools can turn one logical action into dozens of approvals.
Every `code_eligible=True` write tool follows this rule: when the
provider operation accepts a batch, the tool must accept that batch as one
list-shaped argument and declare an editable `records` presentation exposing
every bounded row before approval. The operator-edited row set becomes the
effective arguments sent through dispatch and bound into the terminal audit
digest. Singular calls are not bundled artificially when the provider has no
batch operation, and workflow-scoped grants (approving future, unreviewed
arguments) are deliberately excluded.

## Untrusted data: whole-interpreter taint

Code mode adds one threat channel: **tool outputs consumed by model-authored
code**. Data can flow between tools without model narration, so malicious
content can influence a later call without appearing in the transcript. An
ordinary Python transformation also erases the `UntrustedNode` shape before
the final value returns to the model.

The bridge applies conservative whole-interpreter taint rather than data-flow
tracking: if any nested result contains an `UntrustedNode`, the interpreter is
marked tainted (with a bounded, deduplicated source list), and taint stays
sticky through caught exceptions, failed scripts, and suspension. A tool that
returns untrusted values without a node, as the dataset tools do, reports
their sources to the bridge instead, on failure as well as success. Taint
belongs to the session, not the script: later scripts in the run start tainted,
because the data is still in the interpreter. Only a fresh interpreter clears
it (`restart`, an oversized dump, a resource limit, or a stopped worker). A tainted script's final
value and captured print output are wrapped in one server-minted
`UntrustedNode` with `source_kind="code_mode_workflow"`; the per-source detail
travels in trace/audit metadata. A tainted interpreter can never use an
unattended envelope grant to auto-execute an effectful nested call — the call
suspends for approval, and the approval card and audit record identify the
untrusted derivation. `threat-model.md` §7 records the full contract and its
tests.

## Eligibility rules

Every `RuntimeToolDefinition` declares `code_eligible: bool` explicitly —
eligibility is never inferred from effect, provider, schema, or policy.
Import-time validation forbids `True` on runtime machinery (delegation,
always-mounted internals, `report_completion`, `run_code`,
capability-loading tools).

An eligible tool must return data that is useful to compose and that Monty can
serialize, and already be selected and allowed for the agent, workspace, and
context. Eligible tools defer loading like any other tool, and a script can
still call them before the model discovers them. Support for Model Context
Protocol (MCP) tools is pending.
Binary or multimodal producers, conversational acts, memory, planning, skill loading, delegation, and
completion reporting are direct-only: they are conversation-shaped, not
data-shaped.

`fetch_url`, `check_urls`, and `inspect_page` are eligible because they call
no model and return JSON-safe data. Their server strings arrive as
`web_fetch` nodes, so any script that reads, checks, or inspects a URL is
tainted. `measure_page_speed` is eligible on the same terms: it calls Google
PageSpeed Insights, not a model, returns its final URLs as `web_fetch` nodes,
and keeps Google's other strings in a report File that `read_file` returns as
a node. `ask_url` stays direct.

Helper-native tools also stay direct unless they return text-only JSON-safe
data and send content only to a configured model provider. Native `classify`
and active workspace-defined `classifier_{name}` tools meet that exception:
their server-enforced closed label sets keep the composable return data-shaped.
Workspace definitions are loaded at the start of each run, so saved changes
apply to the next run. Each result's `value` is copied exactly from the
corresponding validated tool input after the helper returns; the helper can
author only the index and closed-set label, never arbitrary result text.

## Trace and replay

Bridge-internal calls are not Pydantic AI message parts, and live SSE events
are observation channels, not replay sources. The durable representation is
trace metadata attached to the outer `run_code` result
(`code_mode_trace`). Each entry carries stable order, the nested and parent
call ids, tool name, an effective-arguments digest (never unrestricted
arguments), a presentation-resolvable summary, status (succeeded, failed,
pending, denied), and a bounded result or failure excerpt. An entry is
`running` while its call runs and `cancelled` if the call is stopped; neither
is ever persisted, because a script saves its trace when it suspends,
completes, or fails, and saves either status as `failed`. A failed script's
trace rides on its failed `run_code` part, so its nested rows reload like a
completed script's. A new script's trace also records `session`: whether it
continued an earlier session, the size of the session it left, and any reason
the session was dropped.

The completed run trace retains each nested result as **application-only
presentation evidence**, bounded per call by `max_public_result_chars` (or
`AGENT_STRUCTURED_RESULT_MAX_CHARS` when unset) and per script by
`AGENT_CODE_MODE_STATE_MAX_BYTES`. Results within that budget keep every row
for replay without entering model context; oversized list-shaped results
project to a file-free preview (`preview: true`, `data`, `lists`) for both
live SSE and persisted traces while the script still receives the full value
up to `AGENT_CODE_MODE_VALUE_MAX_BYTES`. Non-previewable oversized results and
later results past `AGENT_CODE_MODE_STATE_MAX_BYTES` emit and store their
bounded trace excerpt with `presentation_truncated`. Tools with a governed
`public_result` contract use that user-only value for replay and live SSE
while only `return_value` enters the sandbox. The settled Code Mode card
separately renders the outer result as "Output sent to model": the bounded
final expression, not a copy of the presentation values.

The web renders Code Mode rows exclusively from this metadata
(`apps/web/src/features/conversations/components/`), and live and reloaded
turns must be identical for success, failure, suspension, resumption, expiry,
and legacy turns. Pending approvals are never hidden behind a collapsed
container. Live progress streams over the existing SSE protocol
(`workflow.state` plus the ordinary `tool.*` events); the client accepts new
event names before the server may emit them, so protocol changes deploy
client-first. Every `run_code` call sends `workflow.state` `started` and then
exactly one closing state: `completed`, `suspended` (waiting for approval),
`failed` (including a refused second suspension, an oversized state, or a
redraft after a failed restore), or `cancelled`.

## Model guidance

The `run_code` description (`tools/code_mode.py`) is the only
model-facing guidance: the choice rules above, the last expression as the
result, intermediate results as variables to reduce rather than payloads to
return, the exceptions that failed and denied nested calls raise, the
document tools and `read_table` for files, the dataset tools for large
tables, and the call, time, result, and
output limits rendered from the `AGENT_CODE_MODE_*` settings, and the session
rules: scripts share one sandbox until the person's next message, so read an
earlier script's variables (after a success as well as a failure) to filter or
narrow data instead of calling the tool again, await every call in
the script that makes it, assign `None` to free space because there is no
`del`, and pass `restart=true` for a clean sandbox. Its sandbox syntax and import claims match the
probes of the pinned interpreter
(`tests/services/agents/runtime/code_mode/test_monty_probes.py`). Change both
together. A failed script's result is also guidance: it lists the nested calls
that ran and which writes succeeded or may have run, so a rewrite doesn't
repeat a write, and either the variables it left or a note that the sandbox
was reset. The operator sees no Code Mode setting.

## Module layout

```
apps/api/
  core/settings/code_mode.py           # AGENT_CODE_MODE_* bounds + cross-validation
  services/agents/runtime/
    tools/code_mode.py                 # run_code definition, guidance, and per-run factory
    code_mode/
      executor.py                      # Monty worker pool, execute/resume drivers
      bridge.py                        # nested dispatch, taint, trace, bounds, suspension
      metadata.py                      # nested-dispatch metadata keys shared with dispatch
      state.py                         # durable resume artifact build/load/clear
      approval.py                      # trusted nested-approval metadata contract
apps/web/src/features/
  conversations/components/            # Code Mode card, nested-call rows, approvals, replay
```

Tests live in `tests/services/agents/runtime/code_mode/` (the tool factory,
bridge parity, taint matrix, executor, durable state, settings) and
`tests/scenarios/test_code_mode.py` (end-to-end suspension/resume across
process boundaries, batch approvals, hostile-output framing, role denial,
unmounted tool names). `tests/scenarios/test_tool_search.py` covers a
deferred tool that is discovered and then called directly and in a script.

## Building on it

- **Making a tool code-eligible**: set `code_eligible=True` on its
  `RuntimeToolDefinition` and declare an `output_model` so the model sees its
  return schema. If it writes and the provider has a
  batch operation, follow the batch-consent rule above: one list-shaped
  argument, an editable `records` presentation showing every row, and a
  declared maximum batch size.
- **Changing bounds**: adjust the `AGENT_CODE_MODE_*` settings; the settings
  validator keeps timeouts and snapshot/state budgets internally consistent.
- **Upgrading Monty or Pydantic AI**: both contracts are load-bearing. Monty
  is exact-pinned because serialized snapshots have no cross-version
  guarantee; the probe test suite is the checklist of behaviors to re-verify
  (resume mappings, resource-limit semantics, boundary conversion, the import
  allowlist) before a bump lands. The bridge's inner-`ToolManager`
  construction mirrors the framework's own path, so a Pydantic AI upgrade
  must re-check that seam.

Some extensions are deliberately excluded until their prerequisite design
exists, rather than being half-supported: parallel nested dispatch (needs safe
session isolation), script access to MCP-derived tools (which need a
threat-model delta for MCP output flowing through scripts),
in-sandbox tool discovery, workspace-level controls, workflow-scoped tool
grants, because consent can cover unreviewed future arguments, a deduplicating
execution ledger that could replay past writes instead of the fail-closed
recovery branch, and object-storage snapshot offload. Treat these as design
decisions to revisit explicitly, not gaps to patch in passing.
