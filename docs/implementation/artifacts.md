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
widget.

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

## In the app

`ArtifactPreviewFrame` shows a version with settings in `ArtifactFrame`, and
any other `html` version in the plain signed frame. `ArtifactFrame` is
`WidgetFrame` with the Artifact's data route, so the port, the data hook, the
link dialog, and the prompts are the widget's.

- The card and the detail header show a **Live** badge. The list route returns
  `is_live` for it.
- **What This Uses**, in the line under the preview, opens the list of
  accounts the version reads.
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
  read, and what an earlier version and a shared Artifact return.
- `apps/api/tests/routes/artifacts/test_artifact_routes.py`: the policy, the
  kit's place, the share refusal, and the check on an edit.
- `apps/api/tests/scenarios/test_widget_tools.py`: the tools check the page
  before reading, and an update keeps the settings.
- `apps/web/tests/widget-kit/kit.test.ts`: the kit in an Artifact, and the
  guide's example.
