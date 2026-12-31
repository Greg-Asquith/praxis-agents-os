# Tool dispatch and approval contracts

Read this before changing tool registration, result contracts, entity
references, or approval fields. Preserve the
[governance boundaries](../architecture/governance.md). Backend paths are
relative to `apps/api/`; frontend paths to `apps/web/`.

## Startup assembly

Process startup composes built-in job handlers, internal entity resolvers,
core runtime tools, and enabled integration providers through the idempotent
`services/runtime_catalogs/assemble_runtime_catalogs.py` operation. Registry
modules define registration and lookup only; do not add contribution imports
to their module scope. The API lifespan, worker supervisor, standalone worker
entry points, maintenance commands, eval runner, and test bootstrap must
assemble before dispatching work so invalid providers fail before the process
serves or claims work. Assembly serialises callers, and a failed attempt makes
the process unusable so partially registered catalogues cannot be retried. The
provider-native and file-tool package initialisers are namespace-only;
assembly imports their concrete contribution modules so route and utility
imports cannot populate a partial catalogue.

## Tool selection and mounting

An agent selects tools in one of two modes. With `all_tools` off, it selects
the names in `tool_names`. With `all_tools` on, it selects every configurable
tool, including workspace-defined tools and tools registered in later
releases, minus `excluded_tool_names`. The agent API accepts `tool_names` only
without `all_tools` and `excluded_tool_names` only with it. For an all-tools
agent, `AgentRead.tool_names` reports the resolved selection.
`registry.resolve_selected_tool_names` owns the rule.

`build_runtime_tools` mounts `auto_mount` tools plus the selection, then drops
any tool that the workspace has disabled, whose `availability_check` fails,
or whose integration binding has no compatible active context. New agents
start with no tools. In the agent form, **Enable all tools** turns on
`all_tools`, turning a tool off records an exclusion, and **Disable all
tools** returns to an empty explicit selection.

Mounted tools defer loading by default: the model sees only their names
through Pydantic AI tool search. It loads a tool's schema once it searches for
it. `runtime/tool_search.py` configures the search with a callable strategy,
so Anthropic and OpenAI Responses run it through their client-executed native
surface (the prompt cache survives discovery) and other providers call a local
`search_tools` tool. Pydantic AI fixes the arguments to one `queries` list, so
the description asks for provider-first queries with one broad noun
("Google Ads campaign", "platform artifact"). The strategy recognises every
registered provider by key, display name, or the display name's first word
("Outlook" names both Outlook providers). A query that names a provider only
matches that provider's tools, and returns nothing when none are mounted; a
provider on its own returns all of them. "platform" covers every tool whose
provider isn't a connected service, such as core, native, web, Knowledge
Base, and workspace classifier tools. A search returns at most 30
tools, undiscovered ones first, so repeating a full search loads the rest.
The conversation renders the search as a **Find Tools**
row that lists the discovered tools by label
(`apps/web/src/features/conversations/components/tools/runtime/tool-search-row.tsx`).
Definitions that the model needs on most turns set
`defer_loading=False`: files, datasets, memory, knowledge search and reads,
skill search and loading, planning, delegation, `run_subagent`, `run_code`,
`report_completion`, and the two context selection tools.
Integration, native helper, artifact, chart, skill-authoring, and
workspace-defined tools defer. Deferral changes only schema visibility;
selection, policy, approval, and dispatch are unchanged. Code-eligible tools
also mount inside `run_code`, which every agent has beside its direct
tools. That toolset ignores deferral, so a script can call any mounted
code-eligible tool.

When a conversation or schedule has no selection for a connected provider,
including a conversation whose workspace default left the provider out, the
active context prompt block adds one line naming that provider. In a
conversation, the line tells the agent to ask the user to select it in the
context picker; in a schedule, to report that it wasn't selected. The runtime
lists only providers with an active or degraded connection, at least one
enabled resource, and at least one selected, workspace-allowed tool on the
agent. Nothing mounts for those providers. Delegated runs use the root run's
source.

### Agents that select context

`workspaces.agent_context_selection_enabled`, off by default, lets an agent
select an account itself. When it's on, an interactive run whose agent has at
least one integration tool also mounts `list_available_context` and
`set_active_context`. They aren't configurable, and scheduled, delegated, and
event runs never mount them. Each call checks the switch and the trigger
again, so turning the switch off stops a run that is already going.

`set_active_context` is an internal write that stays allowed for `read_only`
members, who can also select context by hand.
`services/integrations/context/add_agent_selected_context.py` enforces the
rules under the conversation's row lock: it only adds, it refuses a provider
that already has any selection, including an unavailable one, and every target
must be an account that the person could pick and that the agent's tools can
use. A Context Group needs at least one such account.

The selection takes effect in the same run:

- `build_runtime_tools` also mounts the agent's integration tools that have no
  compatible account. A `prepare_tools` hook in `runtime/capabilities.py`
  hides them at each step until one is selected.
- `RuntimeDeps.active_context` reads a mutable holder, which the tool updates
  after it commits. A change the person makes in the picker during the run
  waits for the next message, with one exception: if they cleared a provider's
  accounts and the agent then selects for that provider, the cleared accounts
  leave the run.
- The system prompt and the `run_code` description stay fixed for the run, so
  the prompt cache survives. The description leaves hidden tools out, and a
  script that calls one fails as if the tool didn't exist.
- The tool result tells the model to search for the provider's tools, which
  load on the next step.

The prompt line for an unselected provider then tells the agent to select it
when the request makes the source clear, and to ask when several could fit.

## Results, references, and consent

The following contracts apply in this area:

- Tools that need richer transcript evidence than the model should receive may
  return `ToolReturn` with the bounded, output-model-validated payload in
  `return_value` and an explicitly safe `public_result` in metadata. The
  metadata is persisted and streamed to the application but is never sent to
  the model. Such tools must declare `max_public_result_chars`; dispatch makes
  the public value JSON-safe, redacts sensitive-key values, applies the same
  output model, and enforces that serialised budget. Keep provider-side fields
  bounded by the tool's product limits and exclude credentials or other
  application-only metadata at the source.
- Tool exceptions that reach dispatch end the run unless dispatch can prove
  they had no external effect. An `IntegrationError` whose failure disposition
  is rejected or not dispatched, or any non-ambiguous integration error from a read tool, is
  audited as a failed invocation and then raised to the model as a retry
  carrying the sanitised `user_message`, so the model can correct its request
  or report the failure. Ambiguous mutations and unverified-mutation errors
  keep failing the run so recovery evidence records them. Write tools with no
  disposition also fail the run. Tools should still raise a specific retry
  where they can name the fix, as the Google Ads report-field tools do for
  unknown field and resource names. A retry streams as a `tool.result` event
  with outcome `retry` and is persisted as a retry prompt, so both the live
  and reloaded transcript show it as a failed call. Provider presenters must
  render failed and unknown activities themselves instead of parsing the
  message as a result.
- Integration context runners isolate provider failures inside result envelopes.
  An `unverified_mutation` entry retains correlated unverified operation evidence,
  while dispatch completes the invocation and the run can continue, including
  in Code Mode. Invocation or run completion does not confirm the external
  write. Another external write still requires its own applicable approval;
  an uncertain mutation must not be replayed automatically.
- Opaque tool targets use the runtime entity-reference contract. Internal
  resolvers stay under `services/agents/runtime/entity_references`; concrete
  provider reference models and resolvers stay in their provider package and
  publish only through the generic integrations seam. Scoped provider tools
  expose provider-owned scope/entity IDs only, resolve the provider scope to
  the canonical compatible active-context resource at execution, and target
  only that resource. Never serialise integration-resource or connection UUIDs
  in a scoped reference, bypass active-context resolution, or fan an entity ID
  out across compatible accounts.
- Presentation argument fields must name top-level input arguments; registration
  rejects any other key. A tool whose only parameter is a reference model must
  annotate it with a `Field` description, because Pydantic AI otherwise unwraps
  that parameter and the model sends its fields without the wrapper key that
  approvals and presenters read.
- `ToolPresentation.form_schema` optionally publishes provider-owned JSON
  Schema through `GET /tools/presentations`. Custom approval presenters read
  choices, defaults, and bounds from this metadata. Providers build it from
  their request contracts and may include provider-owned `x-` annotations for
  controls. It does not grant edit permission or replace server validation;
  `arg_fields` still declares the editable arguments. Providers that require
  this metadata must show recovery guidance when it is unavailable.
- Approval overrides are governed by the server-owned field declarations:
  locked values cannot change, and entity values must be structured references
  that are reauthorised immediately before resume.
  A locked entity field compares by reference identity. If only display details
  differ, the server keeps the agent's original reference and resolves it again.
  Entity lookups carry the calling tool's integration binding. Write pickers
  search writable resources only; exact resolution rejects read-only targets
  before resolving credentials or fetching provider metadata. The same shared
  `write_not_permitted` audit records cover dispatch and approval resolution,
  including permission loss after review. A rejected resume leaves the approval
  pending so the operator can choose an authorised target or deny the request.
  Read tools can still resolve targets in read-only resources.
  A tool may add trusted display-only approval arguments from resolved runtime
  context; persist them as presentation metadata and keep the original tool
  arguments as the only replayable execution payload.
  Editable `datetime` fields accept local date-time strings in
  `YYYY-MM-DDTHH:MM` or `YYYY-MM-DDTHH:MM:SS` form, without an offset or zone.
  Editable `boolean` fields accept JSON booleans only. Validate effective values
  before direct or nested resume, including approvals without edits. Secondary
  scalar fields may be absent or null; primary fields require a valid value.
  Edits to declared string fields preserve the reviewed value exactly,
  including whitespace and empty HTML bodies. Tool input validation owns
  required-value rules.
  Editable `html` fields use the shared email editor
  (`components/editor/email-editor.tsx`). The approver types into the email as
  it will be sent, with a toolbar for text style, bold, italic, underline,
  colour, lists, links, and tables; there is no source view. Jodit edits the
  email's own DOM in an opaque-origin frame on `/editor-frame.html`, so markup
  the person doesn't touch is sent unchanged. The field counts as edited only
  after a person's input: loading the email never produces an edit, so an
  untouched card approves the agent's exact HTML. The editor mounts on pending
  cards only, because each frame downloads its own copy of the editor. Settled
  cards and read-only HTML use `HtmlContentFrame` on `/preview-frame.html`,
  which grows to fit the email. See the
  [threat model](../architecture/threat-model.md#6-browser-rendering-of-provider-content).
  Editable `markdown` fields use the shared Markdown editor
  (`components/editor/markdown-editor.tsx`), which also edits skill
  instructions, agent instructions, and Markdown Artifacts. The approver edits
  the document with the same toolbar, without underline or colour, which
  Markdown can't hold. MDXEditor saves GitHub Flavoured Markdown with `-`
  bullets. HTML and prompt tags such as `<instructions>` show as source text
  and save exactly as written. Code blocks edit as plain text and keep their
  language. The field counts as edited only after a person's input, so the
  editor's tidying on load (table padding, bullet markers) never changes what
  an untouched card approves. The editor loads on first use.
  Editable `records` fields also enforce their declared minimum row count and
  required columns before resume, even when the operator approves without edits.
  A secondary records field stays optional when omitted or null; a supplied
  list must meet the same declared constraints. A null cell in an optional
  column counts as unset; required columns still reject null. Declared `scalar_or_list`
  record cells accept text, finite numbers, or lists of those values. They
  reject booleans and nested objects. Provider forms can use these cells for
  filter values that vary by operator.
  A `code_eligible=True` write backed by a provider batch operation must expose
  that operation as one bounded list-shaped call with a faithful editable
  presentation. The complete reviewed row set is the consent boundary; do not
  replace it with sequential single-row calls or workflow-scoped grants.

Knowledge references include server-derived `scope` for workspace and platform
citations. Search and resolution admit only visible documents in the active
workspace or published platform entries. Re-resolution refreshes ownership from
the database rather than trusting the supplied reference's display metadata.
Platform Knowledge content uses the shared untrusted-content node and model-only
framing through the existing search and read tools.

Platform `read_file` text uses the same node with server-derived File and
revision provenance. The byte slice remains bounded before model framing.
The transcript decoder accepts the node and the existing workspace text result.

## Transcript approvals

The following contracts apply in this area:

- Per-tool-call UI (approvals, live status, results) renders inline in the
  tool row within the transcript, not as separate blocks.
- Failed calls without a dedicated failure presenter use the normal tool
  result card in live and saved transcripts, including nested calls. The
  card keeps the tool's name, icon, **Failed** badge, expand/collapse control,
  and **Details** menu for request fields. It starts collapsed; expanding it
  shows the error and any retry explanation.
  Missing error text gets an explicit fallback. Retry outcomes explain that
  the agent received the error and can adjust its next attempt; they do not
  claim a retry has started. Subsequent attempts retain their own activity rows.
- Calls without a recorded result use the same expandable card with a neutral
  **Stopped** badge when their run is terminal. This applies before custom
  tool presenters, so a missing result cannot appear successful. The expanded
  card shows the run's reason without claiming that the tool failed. Saved
  interrupted returns use **Stopped** with their recorded explanation, and
  unrecognised outcome values remain **Unknown**.
- Declined tool rows use the **Declined** badge, never **Failed**, and show the
  operator's reason when they provided one.
- Approval presenters may consume server-owned display arguments prefixed with
  `_`; generic fallback fields hide that presentation metadata, and approval
  replay uses the separate executable argument payload. Decision merging rejects
  edits to these reserved display keys, including stale or injected edits.

## Retained results and artifacts

Oversized direct structured read results use an internal File snapshot.
`AGENT_STRUCTURED_RESULT_MAX_CHARS` defaults to 128,000 characters, and
`AGENT_RESULT_PREVIEW_ROWS` defaults to 50 rows per list. A tool's
`max_result_chars` overrides its value-type default. Write tools and Code
Mode retain their existing separate bounds and evidence. Multimodal
returns keep their existing transport rather than entering JSON storage.

Dispatch validates the original output and the projected data against the
tool's output model. A strict runtime envelope carries `preview: true`,
`data`, per-list `total` and `shown` counts, and a typed `file_reference`.
An optional `preview_list_path` selects a dotted list path, with `*` for
fan-out entries. Automatic discovery preserves account envelopes and
errors while previewing their nested lists. Scalar metadata stays intact.
Results whose metadata and one row per non-empty list cannot fit produce
a retry explaining that the query needs narrowing.

The complete JSON snapshot and its File audit commit before dispatch
records successful delivery. Save failures produce a retry for these
read-only calls. The invocation audit records original and delivered sizes
and `result_file_id`. No rows are discarded from a saved snapshot.
An independently committed upload reservation owns cleanup before the write.
The File transaction consumes it atomically. Failed or cancelled transactions
leave that reservation available to the existing upload sweeper; uncertain
commit outcomes do not trigger speculative object deletion.

`read_file` accepts the envelope's typed reference and byte offsets.
`read_table` accepts it with a `lists` entry name and pages the saved rows as
records. Code Mode nested calls keep their complete computational inputs within the
sandbox's existing limits without saving a File; oversized nested results
project a file-free preview (or their bounded excerpt) for live SSE and
persisted trace presentation so transcripts stay within the public result
budget. A nested result over `AGENT_DATASET_AUTO_SAVE_BYTES` from a read tool that
declares `preview_list_path` is saved as a
[dataset](datasets.md#long-reports-are-saved-automatically), and its audit record
carries `result_dataset_id`. In a script, `fetch_url` and `read_file` return text past their model-sized
cut, and return the cut copy as their public result for the transcript.
Only its bounded final answer enters model context.

The first response contains the preview. Later requests reuse that saved
value without rewriting history or regenerating references. Existing large
historical results are unchanged. This preserves the existing prompt prefix
with respect to this feature; it does not guarantee a provider cache hit.

The live event carries the bounded envelope. `result_preview` metadata
retains the same envelope for transcript presentation. A complete
`public_result` remains available only within its explicitly declared
budget; it never enters model context. The preview also respects that
budget when declared. The shared read presenter unwraps previews for provider
validation and retains per-account counts for rows and field lists. Saved
transcripts prefer `public_result` and keep `result_preview` when merging a
result into its call.

Google Ads reports and field discovery, Analytics standard and realtime reports,
Analytics field discovery, Search Analytics, and BigQuery show previews in their existing tables. **Open complete
result** appears inside the relevant tool card, beside its counts and table.
Loading, retry, and completion messages stay inside that card. The action
loads the saved JSON into the same presenter through the authenticated
Files revision APIs. It reads revision one, which the snapshot pins, rather
than a later edited revision. Queries are scoped to the user and workspace.
Loaded data must match the retained list counts and pass the provider's normal
result parser. Loading and failed reads preserve the preview; failures offer
a retry. No complete-result fetch runs until the operator opens it.

Tables paginate 25 rows at a time. Copy and CSV export include all rows loaded
into the table, so a preview exports only its preview rows. Opening the complete
result includes every retained row. Preview counts refer to returned rows;
provider pagination notes remain separate. Google Ads hides calculated table
totals for previews. Analytics keeps provider-supplied aggregates and sampling
notes. Complete results already present in the transcript need no extra fetch.
This browser-only expansion does not replace bounded model history.

Google Ads reports and field discovery, Analytics standard and realtime reports,
Analytics field discovery, Search Console Search Analytics, and BigQuery declare their public budget
from `AGENT_STRUCTURED_RESULT_MAX_CHARS` when the catalogue loads. Row-report
tools select `results.*.data.rows`, preserving headers, aggregates, sampling
metadata, account identities, and errors. BigQuery selects its root `rows`
list. Analytics and Ads field discovery use automatic list discovery to preview
their field and compatibility lists.
Their shared descriptions direct filtering, ranking, grouping, comparison, and
whole-report calculations to `run_code` so the script receives every row
without saving a File, and point direct-call previews to the envelope's hint.
The model-facing envelope instructs the agent to read saved rows through the
File reference and use list totals as saved-item counts, and prohibits
repeated or split source queries solely to bypass that preview. Further
inspection uses `read_file`; calculations over a saved direct result page the
retained reference through `read_table` in `run_code`. These instructions
describe the agent's data access, independently of the browser's
complete-result control.
Source pagination depends on provider
metadata, not on the difference between preview and saved-item counts.
Google Ads reports fetch every streamed row without adding a query limit.
Analytics standard reports, Search Analytics, and BigQuery collect provider
pages internally before returning a complete result to dispatch. Explicit
top-N limits remain supported. Analytics field discovery returns all matching
fields by default. Realtime Analytics requests the provider's maximum and
discloses any remaining source truncation because the API has no pagination.
The former shared report-row cap and BigQuery result-character cap are removed.
Existing File byte limits and tool timeouts remain; oversized or incomplete
retrieval fails rather than silently dropping rows from a saved report.

The following contracts apply in this area:

- Complete transcript-only tool results may arrive through the persisted
  tool-return `public_result` metadata while the model-facing content remains
  bounded. Present the complete result rather than its model summary; use the
  shared `DataTable` client pagination for large bounded row sets so copy and
  CSV export still operate over all rows. The table footer carries the row
  count, a `summary` of non-zero outcome counts, and the column, copy, and
  download controls, so they stay in view when wide tables scroll.
- Artifact reads and discovery include workspace and published platform content,
  scope labels, and selected version IDs. Platform read text uses the shared
  untrusted-content node and model-only framing. `update_artifact` requires
  `expected_current_version_id` for a platform target and carries that pin
  unchanged through approval. The explicit platform save service rechecks
  live initiating-user authority, publication, and version under lock. Saving
  publishes immediately to every workspace. Delegation preserves the
  initiating user; configured tool policy and run envelopes still apply.
- In a run with the `artifact` principal, every tool that makes a change waits
  for approval, including one inside the workspace, and a tool that can't ask
  is denied. What it reads is kept whole: an answer over
  `WIDGET_DATA_MAX_BYTES` fails, and none is cut short or saved as a file. A
  change's answer has no size check, because the change has been made. See
  [reading through a run](artifacts.md#reading-through-a-run).
- Artifact create, list, read, and update results share the dedicated
  `ArtifactToolRow`. Discovery rows must preserve structured artifact
  references as links to the management surface; reads default to the shared
  typed rendered view with an adjacent raw-content tab, show only the bounded current
  version returned by the tool, and keep image reads metadata-only without
  signed URLs.
- `create_widget`, `update_widget`, and `set_widget_data` results use
  `WidgetToolRow`, which loads the widget only while the row is open. See
  [Home widgets](home-widgets.md#tools).
- A Home widget or an Artifact can call a read tool with no run, outside dispatch.
  `readable_without_run` on the definition allows it for every automatic read of
  a connected account. See
  [account reads without a run](../architecture/account-reads-without-a-run.md).

## Entity and record editors

The following contracts apply in this area:

- Opaque tool targets render through the shared entity field system in
  `src/components/tool-ui/`: hydrate labels from the conversation-scoped API,
  use the server-supplied canonical identity for provider-neutral comparison,
  and keep provider field names out of shared tool UI. Use the shared Base UI
  combobox for editable targets, preserve structured reference values, and fail
  closed as “Target unavailable” rather than exposing a raw ID. Provider
  searches can take seconds, so the field requests the default choice page as
  soon as it mounts and shows a loading row under the proposed target until
  the page arrives, instead of waiting for the operator to open the list.
- Optional editable single-entity fields support selection from an absent or
  null initial value and an explicit clear action. Clearing records a null
  edit, distinct from removing an edit. Required and locked targets cannot
  be cleared. Provider target binding still validates an implicit destination
  when replay resumes.
- Entity lookup payloads and cache keys contain only the field's declared
  `depends_on` arguments. Unrelated name or content edits retain the selected
  target and its verification state. Reference or dependency changes refresh
  the lookup; keys retain workspace, conversation, tool, and field identity.
- A failed approval submit keeps the error on the card and offers Decline
  beside Try Again. Decline reopens the request, so the operator can decline
  it or go back, correct the fields, and approve again.
- Editable record approvals use the server-declared `min_rows` and column
  `required` constraints. An omitted secondary records field stays optional.
  Null cells in optional columns pass validation, and the editor treats them
  as omitted.
  Keep editor feedback, approval gating, and decision merge on the shared
  record-validity helper, and give repeated controls row-specific accessible
  names.
- A `structured` field holds a nested argument, such as Meta ad creation's
  ads with their ad sets, media, and carousel cards, that only the
  provider's own approval card shows and edits. The generic field editor
  skips it. The card sends the whole edited value, and the decision merge
  accepts it only for a declared editable `structured` field. An editable
  `structured` field requires the tool's `approval_input_model`, which is
  the only server check of its shape. Nested references in it aren't
  re-resolved on resume, so the tool must re-read them before acting.
  A structured field can declare `entity_kinds`; the entity lookup route
  then searches or hydrates one of those kinds when the request names it as
  `entity_kind`, and refuses any other kind.

The `services.integrations.approved_display_args` helper returns retained
server-side display evidence only for the approved run and matching tool call.
It resolves direct and Code Mode approvals and never accepts replay arguments
as evidence. Outlook send-draft uses this to check that the reviewed draft
still matches the provider before sending. Its `proposed_args` returns the
arguments the agent proposed for that call, before any edit or review; Meta
tools use them to hold an edit to what was proposed, such as the campaign of a
new ad set, the source ads of copies, and the objects of budget changes.

## Retained approval reviews

Tools with `approval_review_fields` declare editable arguments whose display
evidence must be refreshed before approval when they change. The first field
must hold entity references, which authorises the review: an `entity` or
`entity_list` selection, or a `structured` field with `entity_kinds`, which
authorises with its first kind. Later fields can be any editable argument.
Resume compares single entities and entity lists by reference identity, in
order, and structured fields as the tool's `approval_input_model` reads them, so
a blank or null option isn't an edit. Registration therefore requires every
structured review field to be a field of `approval_input_model`, and optional
there when the tool's input is optional, so an omitted secondary field
compares as its default instead of asking for a review forever. It compares other fields by value. An
omitted single entity needs no review. A secondary `entity_list` is optional:
the editor can add it when absent and clears it to null, never `[]`, and
resume treats null and a reviewed list as different selections. SharePoint reviews a selected source
and its revision together. `meta_ads_update_status` reviews its status and
object lists so its delivery evidence matches the edited selection. Google Ads
create tools review their nested requests, so Google's dry run covers exactly
what the operator approves.

A tool can instead declare an `approval_review_action`, a card action that
runs in place of the display callback on review, with the pending tool call's
ID. The tool must be mounted in the conversation, but no entity field
authorises the review. The review stores the review fields it acted on under
`_reviewed` in the display arguments, and resume compares the approved
arguments with those values. A proposal has no `_reviewed`, so approval needs
a review even when nothing was edited. The mail merge tools use this for
their required test send ([mail merge](mail-merge.md)).

`POST /agent-runs/{run_id}/review-approval` accepts the root run, current
`approval_revision`, exact `approval_id`, and executable `override_args`. The actor must own the pending run family in the active
workspace. The same family lock serialises review and resume. Reviews preserve
the original expiry and record an audit event. The route allows 120 requests a
minute, because a review can call the provider.

The endpoint validates editable arguments and live entity access, then calls
the tool's display callback. A structured field's nested references aren't
resolved one by one: the review checks the field's entity kind and the active
context, and the tool's own account check holds them to that context. A
`label` inside a structured field is display text: a tool names objects in its
result from its own read, and by ID when the read doesn't find them, never
from the label. It retains `reviewed_args` separately from the
original call and history, including Code Mode snapshots. Display metadata
retains the pin; it is never an executable argument. The refreshed approval
revision covers both sets of evidence. Resume defaults to the retained
arguments and rejects unreviewed source identities. Tools may supply an
`approval_input_model` for cross-field validation before review or resume.

The client submits review only after an operator's action, such as clicking
**Check Changes** or picking a different SharePoint source File. It then reloads the
approval and transcript before accepting a decision. A review changes the
run's revision, but only the reviewed card redraws and clears its edits, since
the retained arguments now hold them. `useInlineApprovals` keeps each card's
unsaved edits and decision until that approval's own proposal (`args`,
`replay_args`, and any vendor confirmation) changes, so **Check Changes** on one card leaves the others as
they were. A new run clears every card. A card keeps anything else it needs
through `retained` and `onRetain` on its approval controls, such as cancelled
items. Shared transcripts have
no review controls. Review failures leave approval pending and permit retry,
correction, or decline. Optional multiline fields accept null so choosing a
File can remove text content; an empty string remains a distinct edit.

### What the agent reads after an edited approval

When an approval runs with different arguments from the proposal,
`compile_approval_decisions` compares the two and writes a short note naming
the changed fields (`services/agents/runtime/approver_changes.py`). For a list
of rows it counts the rows the approver changed and cancelled, and names them
by the agent's own labels. The note never carries values or text a person
typed. The comparison ignores keys that start with `_` and compares entity
references by identity, so canonicalising a target isn't reported as a change.
When a reference has no registered resolver or doesn't validate, the comparison
ignores its display parts and any fields the agent didn't send.

The note travels in the decision's metadata. After the tool succeeds,
dispatch gives the model `{"approver_changes": note, "result": value}` and
keeps the tool's own value in `public_result`, so cards and transcripts read
the same shape as before. An approval without edits adds nothing. The
approvals prompt block tells the agent to treat the changes as the user's
decisions, not faults to undo.

## Scalar approval editors

Editable string fields with declared options remain selectable when their
argument is absent or null. Rendering the picker preserves that original
value until an option is selected. Fields can declare `options_by_field`
and `options_by_value` to restrict choices using another argument. The
frontend filters these choices against the effective approval arguments,
replaces an incompatible selection when the controlling argument changes,
and blocks approval while a supplied value remains incompatible. Options
display in Title Case, in the picker and after a decision: upper-case provider
values such as `LEARN_MORE` read as "Learn More", and common acronyms such as
URL stay upper case. A field can declare `option_labels`, display text for
option values that don't read well, such as model IDs. The image tools use it
to show each model's name, estimated price, and processing location.

While approval is blocked, the approval card states why in its footer, beside
**Decline** and the approve button, so the reason is next to the button it
disables however long the card is.

Approval fields sit on a six-column grid on wider screens. A field's `width`
is `full`, `half`, or `third` of a row; `auto`, the default, makes long text,
lists, records, and entity pickers full width and everything else half.
`show_empty` makes an editable secondary field show its empty editor instead
of an "Add" button, for optional choices the operator should always see.

`secondary=True` marks an input the tool doesn't require. Only a secondary
field accepts an edit that clears a proposed value. An edit that adds a value
the agent left out is accepted on a secondary field or a field that declares
`options`, and refused on any other. Tool registration therefore fails for an
editable field whose input the tool's schema doesn't require, unless the
field is secondary or declares `options`.

Editable date-time fields use the shared input with `type="datetime-local"`
and `step={60}`. Preserve the raw value, including supplied seconds, and remove
an edit when the input is cleared. Boolean fields use the shared labelled
checkbox in a horizontal field and submit the boolean itself. Unchanged
booleans produce no override. An absent or null editable secondary boolean
shows a No change, Yes, or No selector. Rendering or opening the selector does
not add an edit. Selecting Yes or No submits a boolean; selecting No change
removes that edit and preserves the original omission or null value. Primary
boolean fields still require a boolean value.
Both formats use compact grid cells. Decided cards display local date-time
components verbatim, including supplied seconds, independently of the browser
time zone. Timestamps with an offset or `Z` retain instant-style formatting.
Tools that need a time zone declare a separate text field. Date-only fields and
a time-zone picker remain follow-ups for a tool that needs them.

## Approval proposal identity

Stream events and approval reloads use one bounded graph projection. Each
approval identifies its owning run, root run, and suspension batch separately
from the native tool-call ID. Identical native IDs in sibling runs remain
separate decisions. Display fields never replace executable arguments.
The pending approvals list names the actual direct or nested actions,
including actions prepared by specialists.

Approval decisions compile against each leaf's owning context. The direct
path validates canonical effective arguments. The nested Code Mode path binds
the nested call and effective-argument digest to Code Mode decision metadata;
approving the outer `run_code` call only carries that one nested decision. Delegation
carries the child's compiled `DeferredToolResults` in the existing parent-call
metadata. It grants no permission for later nested writes.

## Shared transcript display

Shared chats use the ordinary saved tool results, transcript parser, and tool
presenters. Tools need no sharing-specific declarations. Completed results keep
their existing payloads and `public_result` display metadata.

The conversation read boundary removes system instructions, reasoning, and
approval execution metadata. Calls without a saved result remain hidden,
including calls awaiting approval. The shared renderer also hides activities
marked `awaiting_approval`. It mounts no approval controls or message composer.

Completed shared call and return parts carry the performed display arguments
in `args`, resolved by run and call identity across message pages. Approval
metadata, original proposals, and override history remain private. Nested
Code Mode children with `pending` or `awaiting_approval` status are excluded.
Suspended Code Mode traces live in private run metadata; the normal runtime
persists the completed trace only after the script settles.

## Internal File imports from providers

An internal write can use `provider_query` egress only with an integration
binding that does not require write access. This supports copying provider
bytes into workspace Files through the normal policy, envelope, and audit
paths. Other internal writes retain `none` egress. External writes still
require `external_write` egress and their existing approval rules.

Internal integration writes record returned operation outcomes in the local
mutation transaction. Exception failure audits remain independent. Dispatch records invocation completion after that transaction
commits. A rolled-back File import therefore retains no successful operation
evidence. External-write pending and terminal evidence retain independent
durability, including uncertain provider outcomes.
