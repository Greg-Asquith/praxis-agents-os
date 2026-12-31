# Artifacts that show live data

An `html` Artifact can declare data that the app reads each time a person
opens it: a dashboard, a tracker, or a status page. The Artifacts page marks
it **Live**. It can also declare changes that the person approves one at a
time, and requests to the workspace's model. This page covers what such an
Artifact declares, how it is served and checked, how it gets its data, how it
asks for a change, and how it asks a model. For storage, versions, sharing,
and the Artifacts pages, see [storage and files](storage-and-files.md). For
the design, see
[Artifacts that use tools](../architecture/artifacts-that-use-tools.md).

It builds on [Home widgets](home-widgets.md): the same kit, frame, settings
column, saved answers, and read path.

## Where the code is

| What | Where |
| --- | --- |
| Settings and their limits | `ArtifactSettings` in `apps/api/services/artifacts/widgets/schemas.py` |
| The check on a page with settings | `apps/api/services/artifacts/widgets/validate_artifact_document.py` |
| Adding the kit when a version is served | `apps/api/services/artifacts/widgets/render_artifact_page.py` |
| The served policy | `serving_headers` in `apps/api/services/artifacts/domain.py` |
| The data route | `apps/api/routes/artifacts/get_artifact_data.py` and the service of the same name |
| A source's inputs and the check on their values | `apps/api/services/artifacts/widgets/input_types.py` |
| A lookup | `apps/api/services/artifacts/widgets/look_up_source.py` |
| The kit's form | `apps/api/services/artifacts/widget_kit/scripts/37-lookup.js` |
| A read through a run | `apps/api/services/artifacts/widgets/run_artifact_call.py`, and `apps/api/services/agents/runtime/artifact_call.py` for the scripted model |
| Starting a change, and reading how it ended | `apps/api/services/artifacts/run_artifact_action.py` and `get_artifact_action.py`, with a route of the same name each |
| The kit's action form | `apps/api/services/artifacts/widget_kit/scripts/38-action.js` |
| What an agent declares for an action | `apps/api/services/agents/runtime/tools/artifact_actions.py` |
| A model call | `apps/api/services/artifacts/run_artifact_model_call.py`, with a route of the same name |
| The kit's model call | `apps/api/services/artifacts/widget_kit/scripts/39-model.js` |
| Removing a finished run, and ending an approval nobody answered | `apps/api/services/artifacts/widgets/sweep_finished_artifact_runs.py` |
| The agent tools | `apps/api/services/agents/runtime/tools/artifacts.py` |
| The frame | `apps/web/src/features/artifacts/components/artifact-frame.tsx`, over `WidgetFrame` |
| The approval dialog for a change | `apps/web/src/features/conversations/components/artifact-run/` |
| The agents' guide | `apps/api/services/agents/runtime/internal_skills/artifacts.md` |

## What an Artifact declares

A version's settings are in `artifact_revisions.live_settings`, as a widget's
are. An `html` Artifact with no settings is a plain page, and the column is
null.

| Setting | Limit | What it is |
| --- | --- | --- |
| `sources` | 12 | A read of a connected account, with the rules of a [widget source](home-widgets.md) |
| `slots` | 8 | A named place for data an agent saves with `set_widget_data` |
| `prompts` | 6 | A fixed message that a button types into a new conversation |
| `actions` | 8 | One change the page can ask for, which the person approves each time. See [actions](#actions) |
| `model_calls` | 4 | One request to the workspace's model, with fixed instructions. See [model calls](#model-calls) |

An Artifact has no size. Slot and source keys are distinct, as they are in a
widget. Action keys are distinct from each other, and so are model call keys. A source of an Artifact can take inputs, which makes it a
[lookup](#lookups). A widget's can't.

Settings follow the version:

- `create_artifact` takes `data_sources`, `slots`, `prompts`, `actions`, and
  `model_calls` for an `html` Artifact. Each source is checked and read once
  before anything is saved, and the page is checked before those reads. An
  action is checked and never run, and no model is called.
- `update_artifact` keeps the settings of the current version. A list replaces
  that kind, and an empty list removes it.
- An edit in the app keeps the settings and can't change them.
- **Restore** copies the settings of the version it restores.
- `read_artifact` returns the settings in `live`, in the form the tools take.
- `set_widget_data` writes a slot of an Artifact as it does a widget's.

A version with settings can't have a share link, and can't be published to
every workspace. Both refusals name the reason.

## The check on the page

`validate_artifact_document` runs on every save of a version with settings,
from a tool and from the edit dialog. It runs the usual `html` checks, then
the widget's checks in page mode:

- The page keeps its doctype, `<html>`, `<head>`, `<body>`, and `<meta>`.
- It refuses `<base>`, `<link>`, `<iframe>`, `<frame>`, `<embed>`,
  `<object>`, and any `http-equiv`.
- It refuses `<form>`. The sandbox stops a form before its submit handler
  runs, so a page acts on a button's click.
- It refuses anything loaded by URL, and a call that turns text into markup,
  such as `innerHTML`.
- A key in `app.onData`, `app.switch`, or `data-ask` must be one the version
  declares.
- A key in `app.form` or `app.lookup` must be a source with inputs, and such a
  source can't be read with `app.onData`.
- A key in `app.action` or `app.actionForm` must be a declared action, and a
  key in `app.model` a declared model call.

The error names each problem and its line, so an agent can fix exactly those.

## Serving

`serve_artifact_version` chooses the policy from the version, not the
Artifact. A version with settings gets the widget's policy: `sandbox
allow-scripts`, `default-src 'none'`, Trusted Types with no policy, and
`Connection-Allowlist: ()`. A version with no settings gets the plain `html`
policy. A download is the stored page, with no kit.

`render_artifact_page` adds `kit.css` and the kit's script straight after the
doctype. It finds the doctype with the HTML parser, so one that follows a
comment or a byte order mark is found and the page keeps standards mode. The
script tag carries `data-kind="artifact"`, which tells the kit that it is in a
whole page:

- `widget.css` isn't added. The page has its own layout and scrolls.
- `app.onData(key, render, target)` marks the section named by `target` while
  its data loads, when there is none, and when it fails. The rest of the page
  stays as it is.
- A script error leaves the page on screen.
- The page stays hidden until the app sends its colours, for up to 1.5
  seconds.
- Opened outside the app, each section says to open it in the app.

## Reading data

`POST /api/v1/artifacts/{artifact_id}/data` takes a version, a key, an
optional choice, and `refresh`, and returns what the Home data route returns.

1. The route requires a signed-in member of the workspace.
2. The Artifact must be a workspace `html` Artifact. One that is shared with
   every workspace, or of another workspace, is not found.
3. The version must declare the key. A slot returns what an agent saved.
4. For a source, the version must be the current one. An earlier version
   returns the problem `old_version` and no data.
5. `get_source_data` makes the remaining
   [checks on every read](../architecture/account-reads-without-a-run.md#checks-on-every-read),
   and returns a saved answer or reads the account.

A widget read and an Artifact read count against the same daily limit for
each person.

## Reading through a run

A source can use a read tool with no connected account, if the tool is
registered with `run_read`. `search_knowledge` and `web_search` are. Such a
source has no `account`, in a widget and in an Artifact. It implements
[reads through a run](../architecture/artifacts-that-use-tools.md#reads-through-a-run).

1. `allowed_read_tool` checks that the source's agent still has the tool and
   that the tool needs no approval. A refusal returns `tool_off` and starts
   no run.
2. `read_source` counts the read against the daily limit. A tool registered
   as `metered` also counts against `WIDGET_DATA_DAILY_METERED_READ_LIMIT`
   (50).
3. `run_artifact_call` saves a hidden conversation and a run with the trigger
   `artifact`, and hands the run to the run queue. A person has two of these
   runs under way at most, and the rest wait.
4. The run's model is scripted. It asks for the one saved call and ends the
   run. Only that tool is mounted, so tool dispatch checks the role and the
   policy and writes the audit record as it does for an agent.
5. The answer is read from the run's own record. A result over
   `WIDGET_DATA_MAX_BYTES` fails as `too_large`. It is never cut short or
   saved as a file.
6. The answer is saved for the person who asked and for nobody else.

An Artifact run recalls no memory and writes no usage event. Its conversation
is never listed, opened, replied to, pinned, archived, or shared, and it adds
to no count. A change in an Artifact run always waits for approval, and only
an [action](#actions) starts one. A read that asks for approval is cancelled
and returns `tool_off`.

The agent's tools make the same read once before they save a source, and
show the agent the start of the answer.

## Lookups

A lookup is a source with `inputs`, up to six. The page passes a value for
each on every read, for example a name typed into a box. It implements
[lookups](../architecture/artifacts-that-use-tools.md#lookups).

**Saving one.** The agent gives each input a `name`, a `label`, and an
`example`. The name is the argument it fills, with dots for a value inside a
list or an object, such as `filters.0.value`. `input_type_at` reads the type
from the tool's own argument schema:

| Type | The argument | The field the kit draws |
| --- | --- | --- |
| `text` | A string | A text box |
| `choice` | A string with a fixed set of up to 50 values | A list |
| `date` | A string in date format | A date picker |
| `number`, `whole_number` | A number or an integer | A number box |
| `yes_no` | A boolean | A tick box |

The tool refuses an input that names no single plain value, an example its
type doesn't take, an input on a tool that can reach any web address, an input
with a `switch`, and an input on a widget's source. It reads the source once
with the examples before it saves anything.

**Reading one.** The data route takes `values`, one for each input.

1. `place_inputs` puts each value at its place in a copy of the source's
   arguments. It refuses an undeclared name, a missing value, a value its type
   doesn't take, and a value for an argument the version set. Any `values` for
   a source with no inputs is refused too. Each refusal is a 400.
2. `look_up_source` makes the checks of any read, then allows 20 lookups a
   minute for each person in a workspace. Over that, the answer is the problem
   `lookup_limit`.
3. `read_source` counts the read against the daily limits and reads the
   account, or starts an Artifact run for a tool with no account.
4. Nothing is saved, so each lookup reads again.

**In the frame.** The app sends each source's inputs with `init`.
`app.form(target, key, render, results)` draws a field for each, with a button
named by `data-submit` on the target. It reads the values in each input's own
type, and names the first empty field. `app.lookup(key, values, render,
results)` reads without a form. A later lookup of the same key replaces the
earlier one, whose answer is dropped.

The app passes a lookup to the route only while the frame has focus and the
person's own action, as the browser reports it, and three at a time for each
open Artifact. It never repeats one on a refresh. The server limit is the
security boundary, and the frame's rule protects the person from a noisy page.

## Actions

An action is one tool call that makes a change, with fixed arguments and up to
six inputs. It implements
[actions](../architecture/artifacts-that-use-tools.md#actions).

**Saving one.** The agent gives a `key`, a `label`, a `tool_name`, `args`, and
`inputs`, with `account` when more than one is selected. `declared_actions`
requires a tool the agent has that makes a change and can ask for approval,
and write access to the account. Inputs are typed from the tool's schema as a
lookup's are. Nothing is called. The page check refuses `app.action` or
`app.actionForm` with a key the version doesn't declare.

**Starting one.** `POST /api/v1/artifacts/{artifact_id}/actions` takes the
version, the key, a value for each input, and a request ID that the app makes
for one click. It needs an editing role.

1. The Artifact must be an `html` Artifact of the workspace, and the key one
   the version declares. Anything else is a 404.
2. `place_inputs` checks the values as it does a lookup's. A refusal is a 400.
3. A request ID that already has a run returns that run's status and starts
   nothing. A unique index on the run's saved request ID holds this when two
   requests arrive at once.
4. An earlier version returns `unavailable` with the reason `old_version`.
5. The agent that declared the action must still have the tool, and the
   person must have write access to the one declared account. A refusal
   returns `unavailable` with the reason a read gives.
6. The request counts against `ARTIFACT_ACTION_DAILY_LIMIT` (100) for each
   person in a workspace. Over it, the status is `limited`.
7. An [Artifact run](#reading-through-a-run) starts with the one account as
   its context. The account is saved as the hidden conversation's selection,
   and `resolve_active_context` reads it for the trigger `artifact`. Tool dispatch stops it at the tool's approval, and the route
   returns `awaiting_approval` with the run's ID.

**Approving one.** The app reads the card and sends the decision through the
run's own routes, which are open only to the person the run belongs to. They
see the real arguments and can edit them where the tool's card allows it. The
approval ends after 10 minutes. `artifacts.sweep_finished_artifact_runs`
cancels one nobody answered, so nothing waits behind a closed tab. It locks
the run and checks it again first, so a decision that arrived in time stands.

**Reading how it ended.** `POST .../actions/{run_id}` returns a status and
nothing the tool returned. Only the person who started the run can read it,
and only under the same Artifact.

| Status | Meaning |
| --- | --- |
| `awaiting_approval`, `running` | Not finished |
| `done` | The tool made the change |
| `declined` | The person declined |
| `failed` | The tool refused or failed, or the connected account refused the change |
| `no_result` | The run ended with no answer from the tool, or the account's answer couldn't be confirmed |
| `unavailable`, `limited` | No run was started |

When the status is `done`, the route deletes the answers saved for the
Artifact's sources, so each reads again. Slots stay.

**In the frame.** The app sends each action's inputs with `init`.
`app.action(key, values)` returns a promise of one word: `done`, `cancelled`,
`unavailable`, `limited`, `failed`, or `unknown`. `app.actionForm(target, key,
done)` draws the fields and a button, and writes a line for each ending.

The app passes a request on only while the frame has focus and the person's
own action, which one request spends, and only while no other change is open
anywhere in the app. `ArtifactActionHost`, above every page, holds that one
change. A request it refuses gets `unavailable` and starts no run.

`ArtifactActionDialog` shows the tool's own approval card over the Artifact.
It reads the card by the run's ID, because the run's conversation is hidden.

- A dialog closed before any decision cancels the run and reports
  `cancelled`. So does a frame that has gone by the time the run is waiting.
- After a decision is sent, nothing cancels the run. The dialog stays
  mounted while closed, follows the run to its end, and reports what the
  server says. Anything but `done`, `failed`, or `declined` is `unknown`, so
  the page never invites a repeat of a change that may have been made.
- An approval that ran out reports `cancelled`, and the dialog says so.
- A lost answer to the first request is retried once with the same request
  ID, so it finds the run and starts no other.
- After `done`, the frame reads every source again.

A field on the card that searches an account, such as a picker, and a
preview, a file view, or a save to Files on the card, read the run's hidden
conversation. `get_conversation_for_tool_card` finds it for the person the run
belongs to, and only while the run waits for approval and the approval hasn't
run out. A search is allowed for the run's one tool and no other. Every other conversation route still returns 404.

## Model calls

A model call is one request to the workspace's default model, with
instructions that the version fixes and text that the page sends. It
implements
[model calls](../architecture/artifacts-that-use-tools.md#model-calls).

**Saving one.** The agent gives a `key`, a `label`, and `instructions` of up
to 2,000 characters. Nothing is called. The page check refuses `app.model`
with a key the version doesn't declare.

**Asking.** `POST /api/v1/artifacts/{artifact_id}/model` takes the version,
the key, and up to 20,000 characters of text. It needs an editing role.

1. The Artifact must be an `html` Artifact of the workspace, and the key one
   the version declares. Anything else is a 404.
2. An earlier version returns `unavailable` with the reason `old_version`.
3. The model is the workspace's default model. When it can't be built, the
   answer is `unavailable` with the reason `model_off`. A default on Azure
   always answers this way, because a deployment name belongs to an agent.
   Model calls on Azure are pending.
4. The service ends the request's transaction, so no transaction is open
   while the model answers.
5. The request counts against `ARTIFACT_MODEL_DAILY_CALL_LIMIT` (50) for the
   person, then `ARTIFACT_MODEL_WORKSPACE_DAILY_CALL_LIMIT` (500) for the
   workspace. Each count is committed before the model is called, so a call
   that fails still counts. Over either, the status is `limited`, with the
   reason `daily_limit` or `workspace_limit`.
6. The model runs once, with no tools, for up to 60 seconds. Its instructions
   are a fixed frame followed by the version's own. The page's text is the
   user message, inside the
   [untrusted content frame](../architecture/threat-model.md), with any forged
   marker in it neutralised.
7. The request sets `max_tokens` to 2,000, so the provider stops a long
   answer. Thinking counts towards that limit, so the request turns thinking
   off, or asks for the lowest level on a model that can't turn it off. An
   answer that reached the limit has the status `failed`, and no part of it
   is shown.
8. `run_tiered_helper` records the usage under the purpose
   `artifact_model_call`, for the person, with the Artifact's ID and the key.
   The usage page labels it "Artifacts".

The answer has a status, and `text` only when the status is `done`. A model
error is logged and returns `failed`, with nothing from the provider.

**In the frame.** `app.model(key, text)` returns a promise of
`{ status, text }`. For any status but `done`, the kit puts a line to show in
`text`. The app passes a request on only for an Artifact, a declared key, and
text within the limit, and only while the frame has focus and the person's
own action, which one request spends. So one click makes one request, and a
page can't ask a model when it opens. A member who can only read the
workspace gets `unavailable`.

## In the app

`ArtifactPreviewFrame` shows a version with settings in `ArtifactFrame`, and
any other `html` version in the plain signed frame. `ArtifactFrame` is
`WidgetFrame` with the Artifact's data route, so the port, the data hook, the
link dialog, and the prompts are the widget's.

- The card and the detail header show a **Live** badge. The list route returns
  `is_live` for it.
- **What This Uses**, in the line under the preview, opens the list of
  accounts the version reads. A source with no account has a line under the
  tool's name. A lookup shows **When You Ask, With** and its inputs' labels
  in place of how often it refreshes. An action is listed under what the
  version can change, **Changes It Can Ask For**, with its label, its tool,
  and its account. A model call is listed last, under **What It Can Ask A
  Model**, with its label, and its instructions under **Show Details**.
- **Share**, **Publish**, and **Open In New Tab** don't appear for a version
  with settings.
- A card in the list frames the signed view with an empty `sandbox`, so no
  script runs and no read happens.
- The card of `create_artifact` and `update_artifact` in a conversation shows
  the Artifact with its data, the **Live** badge, and what it reads, and has
  no **Open** button.
- The card of `set_widget_data` for an Artifact names the Artifact and the
  slot, and links to the Artifact. It frames nothing.

## Tests

- `apps/api/tests/routes/artifacts/test_artifact_data_routes.py`: who can
  read, what an earlier version and a shared Artifact return, and a read
  through a run: the hidden conversation, the refusal with no run, the size
  limit, and two runs at once for each person. A lookup: the values it
  refuses, that nothing is saved, and the limit each minute.
- `apps/api/tests/routes/artifacts/test_artifact_action_routes.py`: nothing
  changes before the approval, a declined change, one run for a repeated
  request, who can start one and read how it ended, the refusals that start
  no run, the daily limit, who the card's searches answer, and a change to a
  connected account.
- `apps/api/tests/routes/artifacts/test_artifact_model_routes.py`: the model
  gets the version's instructions and the page's text in one untrusted frame,
  the output limit, the usage row, who can ask, an earlier version, the limit
  for a person and for the workspace, and a failure that returns no cause.
- `apps/api/tests/routes/integrations/test_conversation_preview_routes.py`:
  a preview for an Artifact run only while it waits.
- `apps/api/tests/services/artifacts/test_input_types.py`: the type an input
  gets from a tool's schema, and the values `place_inputs` refuses.
- `apps/api/tests/scenarios/test_envelopes.py`: an Artifact run makes its one
  call and asks before any change.
- `apps/api/tests/services/artifacts/test_sweep_finished_artifact_runs.py`:
  what the sweep removes and keeps, and the approval it cancels.
- `apps/api/tests/routes/artifacts/test_artifact_routes.py`: the policy, the
  kit's place, the share refusal, and the check on an edit.
- `apps/api/tests/scenarios/test_widget_tools.py`: the tools check the page
  before reading, an update keeps the settings, a lookup is typed by its
  tool and read once with its examples, an action is saved without a
  call, and a model call is saved only when the page asks with its key.
- `apps/web/tests/components/html/widget-frame.test.ts`: a lookup needs the
  person's action in the frame and is never repeated on a refresh. A change
  needs it too, one click makes one request, and a widget is refused. A
  model call follows the same rule.
- `apps/web/tests/features/conversations/components/artifact-run/artifact-action-host.test.ts`:
  a second request starts no run, closing before a decision cancels, and
  closing after one never does.
- `apps/web/tests/widget-kit/kit.test.ts`: the kit in an Artifact, the form
  and its values, an action's answer, a model's answer, and the guide's
  example.
