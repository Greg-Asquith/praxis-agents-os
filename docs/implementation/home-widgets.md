<!-- docs/implementation/home-widgets.md -->

# Home widgets

A widget is a small view an agent writes, meant for a person's Home page. It
is an Artifact of type `widget`: a fragment of HTML that runs in a sandboxed
frame, at one of three fixed sizes, with a design kit the server adds.

**Status:** implemented for values written into the widget, data an agent
saves to it later, and buttons that start a conversation. Live data from a
connected account is pending; see
[account reads without a run](../architecture/account-reads-without-a-run.md).

## Where the code is

| Part | Path |
| --- | --- |
| Settings, content checks, and the served page | `apps/api/services/artifacts/widgets/` |
| The kit's styles and scripts | `apps/api/services/artifacts/widget_kit/` |
| The served policy | `apps/api/services/artifacts/domain.py` |
| The frame and its port | `apps/web/src/components/html/widget-frame.tsx`, `use-widget-port.ts` |
| Links, prompts, and data in a frame | `use-widget-links.ts`, `use-widget-prompts.ts`, `use-widget-data.ts`, and `use-frame-click.ts` beside them |
| A saved version with its data | `apps/web/src/features/artifacts/components/saved-widget-frame.tsx` |
| Each person's layout | `apps/api/services/home/`, `apps/api/routes/home/` |
| The Home section | `apps/web/src/features/home/` |
| The tools | `apps/api/services/agents/runtime/tools/widgets.py` |
| The guide agents read first | `apps/api/services/agents/runtime/internal_skills/home-widgets.md` |
| The tool card | `apps/web/src/features/conversations/components/tools/home/` |
| Messages, link rules, and sizes | `apps/web/src/lib/widget-bridge.ts`, `widget-links.ts`, `widgets.ts` |

## The type

- `artifact_revisions.live_settings` holds a widget's settings: its `size`
  (`small`, `wide`, or `large`), its [slots](#slots), and its
  [prompts](#prompts). It is null for every other type.
  Each version keeps its own, so an old version shows at its own size and a
  restore brings its settings back.
- Only the widget tools save one, through `create_artifact(widget=...)` and
  `update_widget`. The general create and edit paths refuse the type, and so do
  share links and publication to every workspace.
- The Artifacts page shows a widget at its size. It hides **Edit**,
  **Publish to platform**, share links, and **Open** for one.

## Content checks

`validate_widget_content` refuses anything the frame would block, and names
each problem with its line so the writer can fix it:

- document tags, frames, `<base>`, `<link>`, `<meta>`, and embeds, even inside
  a comment or a script's text
- `innerHTML` and other calls that turn text into markup, which the sandbox
  blocks
- any address that loads something from outside, in markup or CSS; `data:`
  images and fonts are fine
- a link that isn't an `https:` address, a `#` link, or one of the app pages
  in `WIDGET_LINK_SECTIONS`
- an `app.onData("key")` or a `data-ask` that names a slot or prompt the
  widget doesn't declare; a key the script works out as it runs isn't checked
- content over `WIDGET_MAX_CONTENT_BYTES` (256 KB), or a title over 60
  characters

The checks help the writer. They aren't the security boundary, because a
script can build the same things as it runs. The sandbox and the app's own
checks are the boundary.

## Tools

| Tool | What it does |
| --- | --- |
| `create_widget` | Saves a new widget from a title, a size, a fragment, and any slots and prompts |
| `update_widget` | Saves a new version. It takes only what changes and keeps the rest. An empty list removes the slots or prompts |
| `set_widget_data` | Replaces the data in one slot. The widget keeps its version |

- All three are automatic internal writes with no egress, and every agent has them.
- A failed content check goes back to the model as a retry that names each
  problem, so nothing is saved until the fragment passes.
- `update_widget` reads the current settings after it locks the widget, so a
  size and a title changed at the same time are both kept. For content, the
  last write wins, and the earlier version can be restored.
- `set_widget_data` can also run inside `run_code`.
- `read_artifact` returns a widget's settings in `widget`, so an agent on a
  schedule can find its slots. `update_artifact` refuses
  one and names `update_widget`.
- The `home-widgets` internal skill holds the kit's names, what each size
  should hold, and complete examples. When you add to the kit, add it there.
  Tests check that every name in the skill exists in the kit, and that the
  examples pass the content checks and draw.

The tool card stays closed, and loads the widget only while it is open. It
shows the version that call saved, with **Add To Home**. A new version
reaches everyone who has the widget the next time their Home loads. A new
size doesn't, because each person chooses the size on their own Home. The card
of an update has a button that applies the new size to the person's own Home.
The card of `set_widget_data` names the slot by its description and shows the
widget with the latest data, which can be newer than that call.

## Slots

A slot is a named place for data an agent saves. It reads nothing from
outside. A widget declares up to 4, each with a `key` and a `description`.

`live_data_snapshots` holds one row for each slot that has data: the latest
value, when it was saved, and the agent and run that saved it. There is no
history.

- A write is refused for a key the current version doesn't declare, and for
  data over 64 KB. Values that a JSONB column refuses are cleaned first: NUL
  characters are removed and NaN becomes null.
- `POST /home/widgets/{artifact_id}/data` takes a `version_id` and a `key`,
  and returns `data` and `saved_at`. Both are null before the first write. Any
  member can read a slot that version declares.
- The table's row-level security policy allows a row of the current workspace
  with no `user_id`, or with the current person's. A slot's row has no person,
  so the whole workspace can read it.
- A job runs every `JOBS_SWEEP_INTERVAL_SECONDS` and deletes the rows of
  deleted widgets and of slots the current version no longer declares.

To keep a slot current, a person creates a schedule whose instructions tell the
agent to call `set_widget_data`. Home shows the new data the next time it loads.

## Prompts

A prompt is a fixed message, up to 500 characters. A widget declares up to 3,
and an element with `data-ask="key"` opens one: the app starts a new
conversation at `/conversations/new?prompt=…&agent=…`, with the agent that
wrote the prompt chosen and the text typed in. The app never sends it. If that
agent is no longer active, the person's first active agent is chosen.

**New Widget** and **Edit With Agent** use the same link. **Edit With Agent**
opens the conversation that made the widget when it is the person's own.
Otherwise it opens a new one that names the widget.

## The kit

`render_widget_document` wraps the fragment when it is served, so a stored
widget never holds a copy of the kit and a fix reaches every widget. The
styles are `kit.css` and `widget.css`. The files in `scripts/` run in
filename order inside one function, before any script in the fragment.

Stored widgets depend on the kit's names. Add to them, but never rename or
remove one:

- **Tokens:** every variable in the `:root` block of `apps/web/src/index.css`.
  The app reads its own current values and sends them when a widget starts and
  when the theme changes. The kit holds no colour, font, or radius of its own, so a
  rebrand in `index.css` reaches every widget, including stored ones. If you
  add a variable there, add its name to `TOKEN_NAMES` in `widget-bridge.ts`; a
  test checks the two match.
- **Font:** the app's main font, which is the one `index.css` gives the page.
  The frame can't load a file, so `lib/app-fonts.ts` finds the font files the
  app has loaded and sends their bytes over the port. A widget draws in the
  fallback font until they arrive. A character that needs a file the app hasn't
  loaded also shows in the fallback font. The font's `@font-face` rule must be
  in the app's own stylesheet, served from the app's origin.
- **Classes:** `pw-` for layout, text, data, and states. `pw-hide-small`,
  `pw-hide-wide`, `pw-hide-large`, and `pw-only-large` change what shows at
  each size.
- **`app.ready(draw)`** runs once the page is parsed and the app has sent
  its context. The page stays hidden until then. `app.onContext(redraw)`
  runs on each later change of theme, size, or locale.
- **`app.onData(key, render)`** asks for a slot's data and calls
  `render(data, { savedAt })`. A cover hides the widget while it loads, when
  every slot is empty, and when a read or a `render` fails. A request that
  gets no answer in 35 seconds counts as failed, and a later answer still
  draws. `render` doesn't run for an empty slot.
- **`app.text`, `app.list`, `app.el`** write values as text, never as markup.
- **`app.format`** and **`app.daysUntil`** use the person's locale and time
  zone. A value that isn't a number shows as "–".
- **`app.chart`** has `sparkline`, `bars`, and `donut`. Up to 8 bars have
  their names below them.

A widget fills its box. Charts, lists, tables, and grids take the spare
height, and a widget with none of them spreads its parts from top to bottom,
with a larger `pw-value` at the `large` size.
A widget's own class rules override these.

If a widget throws an error before its first draw, the kit shows a short
message in its place. A later error leaves what is on screen.

## The frame

The API serves a widget with `connect-src 'none'` and `sandbox
allow-scripts`. The frame has the same `sandbox` attribute. The page has an
opaque origin and can't open a window, download a file, or show a dialog.

Two more parts of the response stop a script from sending data out:

- `Connection-Allowlist: ()` refuses every connection the page starts. Only
  Chromium reads it.
- Trusted Types with no policy allowed makes `innerHTML`, `srcdoc`, and similar
  calls throw. The kit's first script, `05-sandbox.js`, closes what that leaves
  in Safari and Firefox: it removes `RTCPeerConnection`, and makes
  `createElement` and its variants refuse a `<link>` or a frame.

If you add a kit script, keep `05-sandbox.js` first. Build elements with
`app.el`, because the kit is under the same rules. See the
[threat model](../architecture/threat-model.md#widgets).

1. The kit posts `app-frame-ready` to its parent as it loads.
2. The app checks that the message came from that frame's own window, and
   answers `app-frame-init` with one end of a `MessageChannel`. It does this
   once for each frame, so a page the widget moves itself to gets no port.
   A new view URL gets a new frame.
3. Everything after that uses the port.

| Message | From | Carries |
| --- | --- | --- |
| `init`, `context` | App | Theme, token values, size, locale, and time zone |
| `font` | App | One font file, with its family, weight, style, and character range |
| `open_link` | Widget | The address of a link the person clicked |
| `prompt.open` | Widget | The key of a prompt the person clicked |
| `data.get` | Widget | A request's `id` and a slot's key |
| `data.result` | App | The request's `id` and `status`, with `data` and `saved_at` when it worked |

The app answers `data.get` only for a declared slot. It gives the same answer
for 5 seconds, so a script in a loop can't flood the API. A message it can't
read gets an error if it has an `id`.

The app opens a link or a prompt only when the frame holds the focus and the browser
reports a recent click, and only one of them for each click. An app page opens in
place. An `https:` address opens in a new tab after the person confirms it
in a dialog that shows the whole address. The dialog doesn't return the focus
to the frame: Chromium would then keep reporting that frame as focused, and
links in other widgets would stop working.

## Home layout

A widget belongs to its workspace, and any member can add it. The layout is
each person's own. `workspace_memberships.home_widgets` holds up to 12 entries
of `artifact_id` and `size`, in display order. It is null until the person
first adds a widget. A layout change is a display choice, so it writes no
audit event.

| Route | What it does |
| --- | --- |
| `GET /home/widgets` | Lists the caller's widgets |
| `POST /home/widgets` | Adds one at the end, at the size it was built for; one already there stays as it is |
| `PUT /home/widgets` | Replaces the whole list: order, sizes, and removals |
| `DELETE /home/widgets/mine` | Clears the caller's own layout |

The data route is under [Slots](#slots).

- Every role can use the routes, and each acts only on the caller's own
  membership. A write locks that row first, so two at once can't drop a widget.
- A read leaves out a widget that is deleted, is in another workspace, or has
  settings that can't be read. `PUT` refuses a list that names one.
- `conversation_id` is set only when the conversation that made the widget is
  the caller's own, because nobody else can continue it.

On the web side:

- **Saves run one at a time.** `useChangeHomeWidgetsMutation` takes one change
  and applies it to the last saved layout when its turn comes. The page shows
  unsaved changes on top of the saved layout. Each change names its result (a
  position, not a direction), so applying it twice does no harm.
- **Frames never move in the page.** A frame that moves in the document
  reloads. `keepDocumentOrder` keeps the cards where they are, and the CSS
  `order` property shows the person's order. `reading-flow` makes the keyboard
  follow that order in browsers that support it.
- **Frames ignore the pointer during a drag.** Otherwise a frame takes the
  drag events and a drop on it is lost. **Move Earlier** and **Move Later** do
  the same job without a mouse.
- A widget loads once its card is within one screen of view.

A widget's page under **Artifacts** has **Add To Home** and **Remove From
Home**. The **Widgets** section on Home shows for everyone. With no widgets, it
says how to get one.
