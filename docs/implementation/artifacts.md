# Artifacts that show live data

An `html` Artifact can declare data that the app reads each time a person
opens it: a dashboard, a tracker, or a status page. The Artifacts page marks
it **Live**. This page covers what such an Artifact declares, how it is
served and checked, and how it gets its data. For storage, versions, sharing,
and the Artifacts pages, see [storage and files](storage-and-files.md). For
the design and the abilities that are still pending, see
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
| Removing a finished run | `apps/api/services/artifacts/widgets/sweep_finished_artifact_runs.py` |
| The agent tools | `apps/api/services/agents/runtime/tools/artifacts.py` |
| The frame | `apps/web/src/features/artifacts/components/artifact-frame.tsx`, over `WidgetFrame` |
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

An Artifact has no size. Slot and source keys are distinct, as they are in a
widget. A source of an Artifact can take inputs, which makes it a
[lookup](#lookups). A widget's can't.

Settings follow the version:

- `create_artifact` takes `data_sources`, `slots`, and `prompts` for an `html`
  Artifact. Each source is checked and read once before anything is saved, and
  the page is checked before those reads.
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
- It refuses anything loaded by URL, and a call that turns text into markup,
  such as `innerHTML`.
- A key in `app.onData`, `app.switch`, or `data-ask` must be one the version
  declares.
- A key in `app.form` or `app.lookup` must be a source with inputs, and such a
  source can't be read with `app.onData`.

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
to no count. A change in an Artifact run always waits for approval. No route
starts one for a change yet, and a read that asks for approval is cancelled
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
  in place of how often it refreshes.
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
- `apps/api/tests/services/artifacts/test_input_types.py`: the type an input
  gets from a tool's schema, and the values `place_inputs` refuses.
- `apps/api/tests/scenarios/test_envelopes.py`: an Artifact run makes its one
  call and asks before any change.
- `apps/api/tests/services/artifacts/test_sweep_finished_artifact_runs.py`:
  what the sweep removes and keeps.
- `apps/api/tests/routes/artifacts/test_artifact_routes.py`: the policy, the
  kit's place, the share refusal, and the check on an edit.
- `apps/api/tests/scenarios/test_widget_tools.py`: the tools check the page
  before reading, an update keeps the settings, and a lookup is typed by its
  tool and read once with its examples.
- `apps/web/tests/components/html/widget-frame.test.ts`: a lookup needs the
  person's action in the frame and is never repeated on a refresh.
- `apps/web/tests/widget-kit/kit.test.ts`: the kit in an Artifact, the form
  and its values, and the guide's example.
