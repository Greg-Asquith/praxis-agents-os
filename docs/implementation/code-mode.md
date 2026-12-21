# Code Mode implementation contracts

Read this before changing sandbox state, nested approvals, or script
replay. The [Code Mode architecture](../architecture/code-mode.md) explains
the design and trust boundaries. Backend paths are relative to `apps/api/`.

## Execution and durable state

Code-mode execution lives under `services/agents/runtime/code_mode/` and
uses the dedicated `core/settings/code_mode.py` mixin. Its lazily created
Monty subprocess pool must close in API, worker, and test lifecycles. The
sandbox has no OS handler or mount; nested calls are serial and must use the
parent's prepared `ToolManager` so validation, approval, hooks, dispatch,
and audit remain the framework-owned path. Durable nested approvals persist
a version-stamped Monty snapshot in workspace-confidential run metadata.
Scripts in one run execution share a Monty session held on
`RuntimeDeps.code_mode_session` and never persisted. `MontyExecutor.execute`
loads it, runs the script, and dumps it on success or on an error that leaves
the interpreter sound; the bridge keeps it with the script's taint, or drops it
when the dump exceeds `AGENT_CODE_MODE_SESSION_MAX_BYTES`, which must stay
below the snapshot cap. A time or memory limit, a stopped worker, or awaiting
an earlier script's call drops it too. A completed resume dumps the session
the snapshot carried. `run_code(restart=true)` clears it first.
Bound the pre-base64 snapshot with `AGENT_CODE_MODE_SNAPSHOT_MAX_BYTES` and
the complete serialised artifact with `AGENT_CODE_MODE_STATE_MAX_BYTES`;
suspension-only presentation evidence is trimmed oldest-first before an
oversized artifact fails closed. A decision authorises only the matching
nested call and validated effective arguments. Captured print
output is persisted cumulatively across suspensions, and every resume uses
only the remaining output budget. Keep script arguments, nested results,
final values, and print output independently bounded.
A script that raises, times out, or fails at the value boundary returns a
failed `run_code` result, not `ModelRetry`. `MontyExecutor.execute` raises
`ScriptFailedError` with the bounded print output, and the bridge turns it
into a `ToolFailedError` whose failed part carries the `code_mode_trace`.
Its content gives the error, each nested call the script made with whether it
was a read or a write and how it ended, the prints, and either the names
the session still holds or a note that the sandbox was reset. A write whose handler
started but didn't return is listed as "may have run". If the script read
untrusted data, the whole content is wrapped in the `code_mode_workflow`
`UntrustedNode`. The model can rewrite the script without spending the tool's
retry budget; run usage limits bound repeated attempts. A failure on the
resume path still degrades to recovery or a redraft result.
When a nested tool that declares `preview_list_path` reports that it returned
only part of its rows, the bridge
adds a `note` naming the call to the script's result, because the script may
leave the `truncated` flag out.
Completed-run nested traces retain each normalised nested result as
application-only presentation evidence, bounded per call by the tool's
`max_public_result_chars` (or `AGENT_STRUCTURED_RESULT_MAX_CHARS` when unset)
and per script by `AGENT_CODE_MODE_STATE_MAX_BYTES`. Oversized list-shaped
nested results project to a file-free preview (`preview: true`, `data`,
`lists`) validated against the tool's output model for both live SSE and
persisted traces while the script still receives the complete value up to
`AGENT_CODE_MODE_VALUE_MAX_BYTES`. Oversized non-previewable results, and
later results once a script fills `AGENT_CODE_MODE_STATE_MAX_BYTES`, keep
their bounded trace excerpt, emit that excerpt over SSE, and carry
`presentation_truncated`, so a script that reads far more than the transcript
can hold doesn't keep it all in memory, SSE frames, or Postgres JSONB. Trace entries record a wall-clock start and, once settled, the
measured execution duration; a resumed approval times only its settlement
execution. Suspended artifacts may omit the oldest presentation values only
to meet the aggregate state ceiling, while retaining their trace summaries
and explicit truncation markers. When a nested tool supplies a governed
`public_result`, that value is the presentation evidence while only
`return_value` enters the sandbox. That evidence must never enter model context. The governed
nested-value and provider product bounds remain authoritative. Keep the
script's model-facing final-result bound materially tighter than the
nested value bound so a faulty reduction cannot flood every later request.

## Script tool resolution

`build_runtime_tools` mounts every allowed tool directly and passes the
mounted code-eligible tools, with their effective policies, to
`build_run_code_tool`. That per-run toolset keeps every tool eager, so a
script can call a deferred tool the model hasn't discovered. A script
uses a tool's direct name and JSON-schema keyword arguments. Code-eligible
tools with an `output_model` set `include_return_schema`, so the model sees
the declared return shape. When you change the sandbox syntax or import
allowlist, update the `run_code` guidance in `tools/code_mode.py` with
the probes.

`run_code` is the only code tool; no provider sandbox runs code. The model
sees the name `run_code`, while modules, settings (`AGENT_CODE_MODE_*`), run
metadata (`code_mode_state`, `code_mode_trace`), and the `workflow.state`
stream event keep their Code Mode names. Scripts have no file access: they
read and change files through `read_table`, `load_dataset`, and the document
tools, which run in worker processes (see [document tools](document-tools.md)
and [datasets](datasets.md)). When a tool that works with files is added or
renamed, update the file bullet in the `run_code` guidance.

A tool that gives a script untrusted values without an `UntrustedNode` must
call `report_untrusted_sources` (`code_mode/metadata.py`) before it returns or
raises. The bridge reads the sources when the call ends and taints the script.

A report over `AGENT_DATASET_AUTO_SAVE_BYTES` reaches the script as a
description of a [dataset](datasets.md#long-reports-are-saved-automatically),
not as rows. If you change its keys, update the dataset bullet in the
`run_code` guidance.

Live `tool.*` events leave out any nested argument that is larger than
`AGENT_STRUCTURED_RESULT_MAX_CHARS`, such as the rows passed to `save_dataset`,
when the arguments as a whole pass that size.

## Transcript presentation

Code Mode scripts render as one collapsed outer row whose children recurse
through the standard `ToolCallRow`; keep live state normalised by parent id,
rebuild replay only from the persisted nested trace, and auto-expand any
nested approval so operator consent is never hidden. Label the children as
tool calls, not script steps: interpreter-side filtering, aggregation, and
branching are meaningful work but are not separate trace children. Prefer a trace's structured presentation result over its excerpt so provider
presenters work after reload. Results within the transcript budget retain every
returned row; oversized nested results use a file-free preview that shows the
preview counts without an **Open complete result** control. Pagination controls
the visible page without discarding loaded rows, and copy/export actions use all
rows loaded in the table. A truncated legacy excerpt gets explanatory fallback
copy, not malformed JSON.
Settled Code Mode rows also expose the complete outer tool result under an
explicitly labelled model-output disclosure so operators can distinguish
what the model received from the richer nested results retained for them.
When nested results contain exact mutation counts, summarise the settled
container in outcome language and keep applied, skipped, failed, and declined
outcomes distinct. Derive this only from retained structured results; do not
infer effects from proposed arguments or a model-authored reason.

## Pending script projection

Approval reloads expose a `workflows` list for root and delegated scripts.
Each entry retains its owning run and delegation reference. Its pending
leaf carries the nested action's identity, editable arguments, and untrusted
data warning. Root stream approval events use these same leaves after
suspension commits, so child script arguments and warnings match reload.

Approval reads reject malformed or unavailable script state instead of
presenting an unverifiable action. A root resume against that state stops with
bounded recovery evidence, preserving completed effects for inspection.

Delegated script decisions compile against the child's saved interpreter
state. The parent carries the child's deferred results, including the nested
call identity and effective-argument digest. A later suspension creates a fresh
batch and requires another decision. Completed nested effects remain in the
saved trace, so continuing a second approval round does not rerun them.

When the approver edited a nested call, its trace entry keeps the
[approver's changes](tool-dispatch.md#what-the-agent-reads-after-an-edited-approval)
note. The script's `run_code` result gives the model each note, prefixed with
the nested tool's name, and a failed script lists them in its failure text.
The script itself receives the tool's unchanged result.

If a delegated script cannot resume safely, family recovery preserves its
completed and uncertain effect references before executable state is cleared.
The main conversation shows that evidence and links to the specialist
transcripts. Recovery does not authorise automatic redrafting or effect replay.
