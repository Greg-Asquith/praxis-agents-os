<!-- docs/implementation/home-widgets.md -->

# Home widgets

A widget is a small view an agent writes, meant for a person's Home page. It
is an Artifact of type `widget`: a fragment of HTML that runs in a sandboxed
frame, at one of three fixed sizes, with a design kit the server adds.

**Status:** implemented for values written into the widget, data an agent
saves to it later, data read from a connected account while Home is open, and
buttons that start a conversation. Reads of real Google Analytics and mail
accounts have worked. The section and its dialogs still need a check in a browser.

## Where the code is

| Part | Path |
| --- | --- |
| Settings, content checks, and the served page | `apps/api/services/artifacts/widgets/` |
| The kit's styles and scripts | `apps/api/services/artifacts/widget_kit/` |
| The served policy | `apps/api/services/artifacts/domain.py` |
| Reads of a connected account | `apps/api/services/integrations/account_reads/` |
| The frame and its port | `apps/web/src/components/html/widget-frame.tsx`, `use-widget-port.ts` |
| Links, prompts, and data in a frame | `use-widget-links.ts`, `use-widget-prompts.ts`, `use-widget-data.ts`, and `use-frame-click.ts` beside them |
| A saved version with its data | `apps/web/src/features/artifacts/components/saved-widget-frame.tsx` |
| What a widget reads, in words | `describe_widget.py` in the API, `widget-source-list.tsx` beside the frame |
| Each person's layout | `apps/api/services/home/`, `apps/api/routes/home/` |
| The Home section | `apps/web/src/features/home/` |
| The tools | `apps/api/services/agents/runtime/tools/widgets.py`, `widget_sources.py` |
| The guide agents read first | `apps/api/services/agents/runtime/internal_skills/home-widgets.md` |
| The tool card | `apps/web/src/features/conversations/components/tools/home/` |
| Messages, link rules, and sizes | `apps/web/src/lib/widget-bridge.ts`, `widget-links.ts`, `widgets.ts` |

## The type

- `artifact_revisions.live_settings` holds a widget's settings: its `size`
  (`small`, `wide`, or `large`), its [slots](#slots), its
  [sources](#sources), and its [prompts](#prompts). It is null for every other type.
  Each version keeps its own, so an old version shows at its own size and a
  restore brings its settings back.
- Only the widget tools save one, through `create_artifact(widget=...)` and
  `update_widget`. The general create and edit paths refuse the type, and so do
  share links and publication to every workspace.
- The Artifacts detail page shows a widget at its size. It hides **Edit**,
  **Publish to platform**, **Share**, **Full Size**, and **Open In New Tab**
  for one.
- A gallery card on the Artifacts page doesn't frame the widget, so a card
  reads no data. It shows the widget's shape and the accounts it reads.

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
- an `app.onData("key")` or a `data-ask` that names something the
  widget doesn't declare, an `app.switch` for a source with no switch, or one
  `app.switch` for sources whose choices differ; a key the script works out as
  it runs isn't checked
- content over `WIDGET_MAX_CONTENT_BYTES` (256 KB), or a title over 60
  characters

The checks help the writer. They aren't the security boundary, because a
script can build the same things as it runs. The sandbox and the app's own
checks are the boundary.

## Tools

| Tool | What it does |
| --- | --- |
| `create_widget` | Saves a new widget from a title, a size, a fragment, and any slots, sources, and prompts |
| `update_widget` | Saves a new version. It takes only what changes and keeps the rest. An empty list removes the slots, sources, or prompts |
| `set_widget_data` | Replaces the data in one slot. The widget keeps its version. It also writes a slot of an [HTML Artifact](artifacts.md) |

- All three are automatic internal writes, and every agent has them. They
  declare no egress, although a check of a source reads the account. Each check
  has its own audit event.
- Before a widget with sources is saved, every choice of every source is read
  once, up to 4 at a time. If one fails, nothing is saved and the model gets the
  reason. The result has the start of each answer in `samples`, marked as
  untrusted.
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
outside, and its key differs from every source's. A widget declares up to 4, each with a `key` and a `description`.

`live_data_snapshots` holds one row for each slot that has data: the latest
value, when it was saved, and the agent and run that saved it. There is no
history.

- A write is refused for a key the current version doesn't declare, and for
  data over 64 KB. Values that a JSONB column refuses are cleaned first: NUL
  characters are removed and NaN becomes null.
- `POST /home/widgets/{artifact_id}/data` takes a `version_id` and a `key`,
  and returns `data` and `saved_at`. Both are null before the first write. Any
  member can read a slot that version declares. [Sources](#sources) use the
  same route.
- The table's row-level security policy allows a row of the current workspace
  with no `user_id`, or with the current person's. A slot's row has no person,
  so the whole workspace can read it. A source's saved answer has a person only
  when it was read through that person's own connection.
- A job runs every `JOBS_SWEEP_INTERVAL_SECONDS` and deletes the rows of
  deleted widgets, and of slots, sources, and choices the current version no
  longer declares.

To keep a slot current, a person creates a schedule whose instructions tell the
agent to call `set_widget_data`. Home shows the new data the next time it loads.

## Sources

A source is one read of a connected account: a tool, its arguments, one account,
and a refresh rate. A widget declares up to 6. The script can ask for a source by
its key and can change nothing about it. The rules are in
[account reads without a run](../architecture/account-reads-without-a-run.md).

- **Which tools.** Every tool that reads a connected account and can run without
  approval. `readable_without_run` on the definition works this out, so a new read
  tool is a source with no further step. Such a tool gets `AccountReadDeps`, which
  has no run, agent, or conversation, so it must not reach for them. A tool that
  makes a change or needs approval can't be a source.
- **Tools with no account.** A read tool registered with `run_read`, such as
  `search_knowledge` or `web_search`, can be a source with no `account`. It is
  [read through a run](artifacts.md#reading-through-a-run), and its answer is
  saved for the person who asked and for nobody else.
- **Switch.** A source can offer 2 to 5 named choices. Each replaces top-level
  arguments. The account and the tool can't change.
- **The agent.** Each source keeps the agent that declared it, so a restore, or
  another agent's change to the content, doesn't change whose tools count.
- **Settings.** `WIDGET_DATA_MAX_BYTES` (256 KB) limits one answer.
  `WIDGET_DATA_DAILY_READ_LIMIT` (500) limits each person's reads in a workspace.
  `WIDGET_DATA_DAILY_METERED_READ_LIMIT` (50) limits those of them that use a
  tool that costs on each call, such as `web_search`.

Some tools take only fixed dates, such as the Search Console report, the Meta Ads
insights report, and the Teams meeting list. As a source, their answer never moves
on, so the agent's guide says to fill a slot on a schedule for those. The calendar
lists default to today when no dates are given.

The data route takes two more fields for a source: `option`, one of its choices,
and `refresh`, which reads again unless the saved answer is under a minute old. With no
`option`, it uses the person's last choice, then the default. The answer has
`option`, `refresh_minutes`, and `problem`. A `problem` with `data` means the
data is an older answer. A `problem` without it says why there is none.

| `problem` | Cause |
| --- | --- |
| `not_on_home` | The widget isn't on the person's Home, and they don't own the run that saved it |
| `old_version` | The request names a version that isn't the current one |
| `tool_off` | The agent is inactive or lost the tool, or the tool is off or needs approval |
| `no_access`, `not_connected` | The person can't use the account, or it needs reconnecting |
| `daily_limit`, `rate_limited` | The person's own limit, or the provider's |
| `timed_out`, `too_large`, `invalid_request`, `provider_error` | The read failed |

`get_source_data` returns a saved answer that is recent enough, and joins a read
already under way for the same one. That works in one API process. With more
than one, each process could make the read once.

On Home, the title bar shows when the data was last updated, or **Out of Date**
with the reason. The menu has **Refresh**, **Refresh Rate**, and **What It
Reads**. `useWidgetRefresh` reads again when the data reaches the rate, only
while the page is in view, and waits 15 minutes after a failure.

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
- **`app.onData(key, render)`** asks for the data of a slot or source and calls
  `render(data, { savedAt })`, again on each refresh. When a refresh fails, what
  is drawn stays, unless the person can no longer read the account. A cover hides the widget while it loads, when
  every slot is empty, and when a read or a `render` fails. A request that
  gets no answer in 35 seconds counts as failed, and a later answer still
  draws. `render` doesn't run for an empty slot.
- **`app.switch(target, keys)`** draws a source's choices as a row of text
  buttons. If a choice can't be read, it goes back to the last one that was.
  Given a list of keys, those sources switch together. Nothing is drawn until
  all of them have the new choice, and if one fails, all stay on the old one.
- **`app.text`, `app.list`, `app.el`** write values as text, never as markup.
- **`app.format`** and **`app.daysUntil`** use the person's locale and time
  zone. A value that isn't a number shows as "–".
- **`app.chart`** has `sparkline`, `bars`, and `donut`. Up to 8 bars have
  their names below them.

A widget fills its box. Charts, lists, tables, and grids take the spare
height, and a widget with none of them spreads its parts from top to bottom,
with a larger `pw-value` at the `large` size.
Beside a chart, a grid keeps its own height. A chart with no items and a
`pw-empty` with no text take no room.
A widget's own class rules override these.

If a widget throws an error before its first draw, the kit shows a short
message in its place. A later error leaves what is on screen.

The same kit runs in an HTML Artifact that shows live data. The server marks
its script tag with `data-kind="artifact"`, and the kit then leaves the page's
layout alone and marks one section for each key. See
[Artifacts that show live data](artifacts.md).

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
| `init`, `context` | App | Theme, token values, size, locale, and time zone. For an Artifact, `init` also carries the inputs of each [lookup](artifacts.md#lookups) |
| `font` | App | One font file, with its family, weight, style, and character range |
| `open_link` | Widget | The address of a link the person clicked |
| `prompt.open` | Widget | The key of a prompt the person clicked |
| `data.get` | Widget | A request's `id`, a slot's or source's key, and a choice if the person picked one. For a lookup in an Artifact, the `values` of its inputs |
| `data.result` | App | The request's `id` and `status`. With `data`, `saved_at`, and the source's choices when it worked, or a `message` when it didn't. A refresh sends another with the same `id` |

The app answers `data.get` only for a declared key and choice. It gives a source's
data only in a browser with Trusted Types. It gives the same answer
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
each person's own, or the [workspace default](#workspace-default) until they
change it. `workspace_memberships.home_widgets` holds up to 12 entries
of `artifact_id` and `size`, in display order, with the person's own
`refresh_minutes` and last choice for each source (`options`) when they set them. It is null until the person
first changes their Home. A layout change is a display choice, so it writes no
audit event.

| Route | What it does |
| --- | --- |
| `GET /home/widgets` | Lists the caller's widgets |
| `POST /home/widgets` | Adds one at the end, at the size it was built for; one already there stays as it is |
| `PUT /home/widgets` | Replaces the whole list: order, sizes, refresh rates, choices, and removals |
| `DELETE /home/widgets/mine` | Returns the caller to the workspace default |
| `PUT /home/widgets/default` | Saves the caller's layout as the workspace default; owners and admins only |

The data route is under [Slots](#slots) and [Sources](#sources).

- Every role can use the routes except the default one, and each acts only on
  the caller's own membership. A write locks that row first, so two at once can't drop a widget.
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
  drag events and a drop on it is lost. **Move Up** and **Move Down** do
  the same job without a mouse.
- A widget loads once its card is within one screen of view.

A widget's page under **Artifacts** has **Add To Home** and **Remove From
Home**. The **Widgets** section on Home shows for everyone. With no widgets, it
says how to get one.

**New Widget** opens a dialog that starts a conversation with an agent, or lists
the workspace's widgets under **From This Workspace**. The list comes from
`GET /artifacts/?artifact_type=widget`, 20 at a time with a search. A row loads
its widget only while it is open, and one row is open at a time. **Add To Home**
appears beside the list of what the widget reads, because adding it is the
consent to those reads. The row reads the widget again each time it opens and
waits for the answer, so the list is never an older version's. A widget that
reads an account has no preview here, since its data shows only on Home.

`WidgetSourceList` says how often the widget reads and shows one line for each
account. **Show Details** lists each read by its tool's name, with every setting.
The same list shows on the tool card, on the widget's page under **Artifacts**, and
in **What It Reads** on Home. Accounts are grouped by ID, so two with the same
name count as two.

### Workspace default

`workspaces.default_home_widgets` holds the widgets that members start with, in
the same form as a member's own list. It is null when there is no default.

- A member whose own list is null follows the default, and sees each change to
  it. Their first change copies the default into their own list, which then
  wins. An empty list is a choice to have no widgets, so it doesn't follow.
- A choice on a widget's switch isn't a change to Home. The app doesn't save it
  for a person on the default, so the next visit starts on the widget's own
  default choice.
- **Set As Everyone's Default** saves the layout of the owner or admin who
  clicks it: widgets, order, sizes, and refresh rates, without their switch
  choices. With no widgets on their Home, it removes the default. A personal
  workspace has no default.
- A follower's widgets read accounts with the follower's own access, as any
  widget does. The change writes a workspace audit event with the widgets before
  and after, because it decides what other people's Homes read.
- `GET /home/widgets` returns `source` (`workspace` or `member`) and
  `has_workspace_default`, which decide what the section's menu offers.
  **Reset To Workspace Default** asks first, because it discards the person's
  own layout.
