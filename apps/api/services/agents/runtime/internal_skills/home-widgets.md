---
name: home-widgets
human_name: Home Widgets
description: Use before you call create_widget, update_widget, or set_widget_data, whenever someone asks for a widget, a tile, or something small to keep on their Home page, such as a countdown, a status, a short list, or a few figures. Covers choosing the size, filling it well, the design kit every widget is built from, what the sandbox blocks, reading a connected account, keeping figures up to date from a schedule, buttons that start a conversation, and complete examples.
---

# Home Widgets

A widget is a small view the person keeps on their Home page and reads at a
glance: days until a launch, last week's figures, a short list of what's due.
You write a small piece of HTML. The app adds its design kit, draws the card
and the title around it, and shows it at a fixed size. A good widget looks as
if it shipped with the product.

The person you work with usually isn't technical. They want the widget, not
an account of how it was made.

## Steps

1. Work out the one thing the widget shows. Ask only when the request doesn't
   say what to show. Otherwise build it.
2. Gather the values with your other tools first. Never invent a figure.
3. Pick the size from the content (see Sizes).
4. Write the fragment with the kit and call `create_widget`. If the tool names
   problems, fix exactly those and call it again.
5. Say what you made in one sentence, and that **Add To Home** on the card
   puts it on their Home. Don't describe the markup.

To change a widget, call `update_widget` on it with only what changes. Don't
create a second one. Find an existing widget with `list_artifacts`. Before you
change its content, read it with `read_artifact`, whose `widget` field gives its
size, slots, sources, and prompts. Everyone who has it on Home sees the new
version, but keeps the size they chose until they click the button on the card.

## Values that stay, and values that change

A widget's script can't fetch anything itself. Choose where its values live:

- **In the script**, for values that don't change. Dates the widget works out,
  such as a countdown, stay right every day. Put the target date in the script,
  not the number of days left.
- **In a source**, for figures one of your read tools can get from a connected
  account (see Sources). They stay current by themselves, so prefer this.
- **In a slot**, for anything else that someone wants kept current, such as
  your own judgement or figures from two accounts (see Slots).

Everyone in the workspace can read what is in a widget's script and slots, so
leave out anything only one person should see, such as the contents of their
mailbox. A source reads with each person's own access, so someone without the
account sees no data.

## Sources

A source is one of your read tools with fixed arguments, on one account. The app
makes the read while the person has Home open, and saves the answer until it is
older than `refresh_minutes`.

1. Call the tool yourself first, to see that it gives what the widget needs.
2. Declare it in `sources`: a `key`, the `tool_name`, and the `args` you called it
   with. Set `account` when more than one is selected. A widget has up to 6.
3. **Use relative dates**, such as `7daysAgo` or `DURING LAST_7_DAYS`. A fixed date
   shows the same week for ever. If the tool takes only fixed dates, use a slot.
4. Ask for only the rows and fields the widget draws.
5. Draw it with `app.onData("key", function (data) {...})`. `data` is what the
   tool returns for that account. `samples` in the result shows its start, so
   check the field names there and call `update_widget` if your script has them wrong.

The function runs again on each refresh, so set values with `app.text` and
`app.list`, which replace what was there.

If a tool can't feed a widget, the error names the ones that can. Each choice is
read once before the widget is saved, and nothing is saved if one fails.

**A switch** lets the person pick between 2 to 5 options, such as a period. In
the source, give `switch` a `label`, a `default`, and `options`, each with a
`value`, a `label`, and the `args` it changes. Then call `app.switch("#period", "key")`.
Put it at the end of the top row, with no label beside it. If you show the dates
too, work them out from the data, so they change with it.

To change several sources with one switch, give each the same option values and
default, and call `app.switch("#period", ["daily", "totals"])`.

**Don't add up people.** Someone who came on two days counts twice, in a report's
`TOTAL` row too. For users over a period, add a source with no date in it.

## Slots

A slot is a named place for data you save, with a key no source has. The widget
draws what it holds, so one `set_widget_data` call updates it for everyone.

1. Declare the slot in `create_widget` or `update_widget`: a `key` in lowercase
   letters, digits, and underscores, and a `description` that a person can read,
   such as "Last week's sessions". A widget has up to 4.
2. Read it in the script with `app.onData("key", function (data, about) {...})`,
   inside `app.ready`. `about.savedAt` is when the data was saved.
3. Call `set_widget_data` straight away with the first values. Until then the
   widget says there is no data yet.

Each call replaces everything in the slot, so send every value, up to 64 KB, in
the same shape each time. Save plain
values, such as `0.084` and `"2026-03-02"`, and let `app.format` write them.
The kit shows its own message while data loads, when there is none, and when it
fails, so don't build those.

A slot changes only when an agent saves to it. A schedule can keep it current,
but you can't create one: the person clicks **New Schedule** under **Schedules**
and chooses you as the agent. Offer to write the instructions to paste in. Those must name the widget and the slot,
say where the figures come from, and give the exact shape to save.

## Prompts

A prompt is a button that starts a conversation with you, such as **Explain
This Week**. Declare it with a `key` and the `text`, then put `data-ask` on a
button: `<button class="pw-button" data-ask="explain">Explain This Week</button>`.
A click opens a new conversation with the text typed in, and the person decides
whether to send it.

- Write the text as the person would say it, with everything a new conversation
  needs, such as the widget's title. It can't see this one.
- The text is fixed. It can't include a value from the data.
- Use one only when there is an obvious next question. Most widgets need none.

## Sizes

The app shows a widget in one of three fixed boxes that never scroll. Pick
the smallest size the content fills. A half-empty large widget looks broken.

| Size | Room for content | What fills it |
| --- | --- | --- |
| `small` | About 240 by 120 px | One value, with a label and one line of context. 1 or 2 data points |
| `wide` | About 510 by 120 px | A value beside a trend or progress bar, or a row of 3 or 4 values. 3 to 5 data points |
| `large` | About 510 by 310 px | A value on top, then a chart beside a list or legend of 4 to 6 rows. Or a table of 6 to 8 rows. 6 to 12 data points |

A chart counts as one data point, and so does each row of a list.

- **Count the rows.** `small` and `wide` hold a table of a heading and 3 rows
  with one caption, or a list of 3 rows with nothing else. Anything more is
  cut off at the bottom. Use `large`, or show fewer rows.
- **Say each thing once.** Show the period the figures cover in a `pw-caption`,
  unless the title or a label gives it.
- **When the content doesn't fill the size, use a smaller size.** Never pad
  with text, repeated values, or decoration.
- **Leave room for the chart.** Above a chart in a `large` widget, use at most
  one row for the dates and a switch, and one row of values.
- **Leave charts, lists, tables, and grids without a height.** The kit
  stretches them to take the spare room. A fixed height leaves a gap.
- **Put a chart and a list side by side** in one `pw-row`, each with
  `pw-fill`. The row then takes the spare height. Stacked, they share it and
  the chart ends up too short to read.
- **When the content doesn't fit, cut it.** Show the top few rows, or offer a
  second widget.

The person can change the size later. Hide the extra parts with `pw-hide-small`, `pw-hide-wide`, `pw-hide-large`, and
`pw-only-large`. `body` is a size container, so
`@container (min-width: 28rem)` rules work too.

## Rules

1. **One job per widget**, with at most 2 links and buttons together. If the person wants more,
   offer a second widget.
2. **Write a fragment.** Markup, one `<style>` if you need it, and one
   `<script>`. No `<html>`, `<head>`, `<body>`, or doctype. The app draws the
   title above the widget, so don't repeat it inside.
3. **Use the kit for everything visual.** Tokens for every colour, `pw-`
   classes for structure, `app.format` for every number, date, and amount,
   `app.chart` for every chart. Never write a hex colour, a font family, or a
   pixel font size.
4. **Nothing from outside.** No scripts, styles, fonts, or images by URL, and
   no `fetch`. The sandbox blocks them and the tool refuses them. Pictures are
   inline SVG or a `data:` image.
5. **Nothing else to operate.** No menus, tabs, popovers, tooltips, or form fields.
   Links, prompt buttons, and one switch are the only things a person can click. Text that might be long gets
   one line; the kit's text classes cut it with an ellipsis.
6. **Links.** Use `<a>`. A link to a page in the app is its path, such as
   `/artifacts/ARTIFACT_ID` or `/schedules`, with no query string. An outside
   link is a full `https:` URL; the person sees the address and confirms it.
7. **Every state.** If a value could be missing, show `pw-empty` with a plain
   sentence instead of a blank or a zero.
8. **Readable by everyone.** Words are real text, not text inside an SVG. Never
   show direction or status by colour alone: `pw-delta` adds an arrow, and a
   `pw-dot` sits beside a word.
9. **Data is text.** Put values on the page with `app.text`, `app.list`, and
   `app.el`. The sandbox blocks `innerHTML` and anything else that turns text
   into markup, and the tool refuses it.

## The kit

Put your whole script inside `app.ready`, so it has the app's colours and the
person's locale and time zone.

### Tokens

Use these as `var(--name)` in your `<style>`. They follow the app's light and
dark themes.

`--foreground`, `--muted-foreground`, `--background`, `--card`, `--muted`,
`--border`, `--primary`, `--primary-foreground`, `--link`, `--success`,
`--warning`, `--destructive`, `--chart-1` to `--chart-5`, `--radius`.

Text sizes in your own CSS use `rem`, between `0.75rem` and `1.75rem`.

### Classes

| Class | What it gives |
| --- | --- |
| `pw-stack` | A column with even gaps. The usual outer wrapper |
| `pw-row` | A row. Add `between` to push the ends apart, `baseline` to line up text |
| `pw-grid` | Equal columns that wrap, for a row of values |
| `pw-fill` | Takes the width left over in a row |
| `pw-label` | A small muted label above a value |
| `pw-value` | The headline value. Add `small` in a row of several |
| `pw-caption` | Small muted supporting text |
| `pw-delta` | A change. `up`, `down`, or `flat` adds the arrow. Add `good` or `bad` for colour: a rise in cost is `up bad` |
| `pw-list`, `pw-list-item` | Rows with a name on the left and a value on the right |
| `pw-table` | A compact table. Names go in the first column. Add `num` to number cells and their headings |
| `pw-badge` | A pill. Add `success`, `warning`, or `destructive` |
| `pw-progress` | A bar: `<div class="pw-progress"><span style="width:60%"></span></div>` |
| `pw-dot` | A status dot. Add `success`, `warning`, `destructive`, or `c1` to `c5` for chart colours |
| `pw-chart` | The element a chart draws in |
| `pw-legend` | A column of dot-and-label rows beside a chart |
| `pw-link`, `pw-button` | A text link, and a button for a link or a prompt (add `primary`) |
| `pw-truncate` | One line with an ellipsis |
| `pw-empty` | A centred message when there is nothing to show. It takes no room while it has no text, and neither does a chart with no items |

### Script helpers

| Helper | What it does |
| --- | --- |
| `app.ready(fn)` | Runs `fn` once the widget can draw |
| `app.onData(key, fn)` | Runs `fn(data, about)` with what a slot holds or a source reads |
| `app.switch(el, keys)` | Draws a source's options in `el` and reads the one that is clicked. `keys` is a key, or a list of sources that switch together |
| `app.onContext(fn)` | Runs `fn` when the size, theme, or locale changes. Needed only for something you draw differently at each size |
| `app.size` | `small`, `wide`, or `large` |
| `app.text(el, value)` | Writes a value as text. `el` is an element or a selector |
| `app.list(el, items, render)` | Fills `el` with one child per item. Text from `render` becomes a list row; an element is used as it is |
| `app.el(tag, attrs, children)` | Builds an element. `children` is text, an element, or a list of them. It drops `style` |
| `app.format.number(v, digits)` | `12,480` |
| `app.format.compact(v)` | `12.5K` |
| `app.format.money(v, "GBP", digits)` | `£1,240.50`. Always pass the currency |
| `app.format.percent(ratio, digits)` | Takes a ratio: `0.125` gives `12.5%` |
| `app.format.date(v, style)` | `14 Mar 2026`. `style` is `short`, `medium`, `long`, or `full` |
| `app.format.time(v)` | `09:30` |
| `app.format.relativeTime(v)` | `in 3 days`, `2 hours ago` |
| `app.daysUntil(date)` | Whole days from today in the person's time zone; negative once passed |
| `app.chart.sparkline(el, values, {label})` | A trend line |
| `app.chart.bars(el, items, {label})` | Bars for `[{label, value}]`, named below when there are 8 or fewer |
| `app.chart.donut(el, items, {label})` | A ring for up to 5 `[{label, value}]` |

Chart items take an optional `tone` of `primary`, `success`, `warning`, or
`destructive`. Always pass `label`, a sentence that says what the chart shows
for someone who can't see it. A sparkline and a donut draw no words, so put the
names and figures beside them. Dates are ISO strings: `"2026-03-14"` for a day,
or a full timestamp with an offset for a moment.

## Example: a small countdown

```html
<div class="pw-stack">
  <span class="pw-label">Acme launch</span>
  <span class="pw-value" id="days"></span>
  <span class="pw-caption" id="date"></span>
</div>
<script>
  app.ready(function () {
    var launch = "2026-03-14"
    var days = app.daysUntil(launch)
    app.text("#days",
      days > 1 ? app.format.number(days) + " days"
      : days === 1 ? "Tomorrow"
      : days === 0 ? "Today"
      : "Launched")
    app.text("#date", app.format.date(launch, "long"))
  })
</script>
```

## Example: a large widget that fills its box

The kit stretches the chart and the list to fill the box. At `wide` that row
hides, and at `small` the change hides too.

```html
<div class="pw-stack">
  <div class="pw-row between">
    <div class="pw-stack">
      <span class="pw-label">Sessions</span>
      <span class="pw-value" id="total"></span>
    </div>
    <div class="pw-stack pw-hide-small">
      <span class="pw-delta up good" id="change"></span>
      <span class="pw-caption">on the week before</span>
    </div>
  </div>
  <div class="pw-row pw-only-large">
    <div class="pw-chart pw-fill" id="days"></div>
    <ul class="pw-list pw-fill" id="sources"></ul>
  </div>
  <span class="pw-caption" id="period"></span>
</div>
<script>
  app.ready(function () {
    var days = [
      { label: "Mon", value: 1510 }, { label: "Tue", value: 1622 },
      { label: "Wed", value: 1718 }, { label: "Thu", value: 1804 },
      { label: "Fri", value: 1905 }, { label: "Sat", value: 1121 },
      { label: "Sun", value: 1240 }
    ]
    var sources = [
      { name: "Organic search", sessions: 5120 },
      { name: "Paid search", sessions: 2980 },
      { name: "Direct", sessions: 1830 },
      { name: "Email", sessions: 990 }
    ]
    var total = days.reduce(function (sum, day) { return sum + day.value }, 0)
    app.text("#total", app.format.number(total))
    app.text("#change", app.format.percent(0.084))
    app.text("#period", app.format.date("2026-03-02") + " to " + app.format.date("2026-03-08"))
    app.chart.bars("#days", days, { label: "Sessions each day, highest on Friday" })
    app.list("#sources", sources, function (source) {
      return app.el("li", { class: "pw-list-item" }, [
        app.el("span", {}, source.name),
        app.el("span", {}, app.format.number(source.sessions))
      ])
    })
  })
</script>
```

## Example: a small widget with a slot and a prompt

Created with `slots` of `[{"key": "orders", "description": "Open orders"}]` and
`prompts` of `[{"key": "late", "text": "Which open orders are late, and why?"}]`.

```html
<div class="pw-stack">
  <span class="pw-label">Open orders</span>
  <span class="pw-value" id="open"></span>
  <div class="pw-row between">
    <span class="pw-caption" id="saved"></span>
    <button class="pw-button" data-ask="late">Ask About Late Orders</button>
  </div>
</div>
<script>
  app.ready(function () {
    app.onData("orders", function (data, about) {
      app.text("#open", app.format.number(data.open))
      app.text("#saved", app.format.date(about.savedAt))
    })
  })
</script>
```

Then `set_widget_data` saves this to `orders`, now and on each scheduled run:

```json
{ "open": 42 }
```

## Example: a large widget that reads an account

Users come from a second source with no date, so nobody is counted twice. At
`wide` the chart hides, and at `small` the dates hide too. Its `sources`:

```json
[{
  "key": "daily",
  "tool_name": "google_analytics_run_report",
  "args": {
    "metrics": ["sessions"], "dimensions": ["date"],
    "date_ranges": [{ "start_date": "7daysAgo", "end_date": "yesterday" }],
    "order_bys": [{ "dimension": "date", "desc": false }]
  },
  "switch": { "label": "Period", "default": "week", "options": [
    { "value": "week", "label": "7 days", "args": {} },
    { "value": "month", "label": "28 days", "args": {
      "date_ranges": [{ "start_date": "28daysAgo", "end_date": "yesterday" }] } }
  ] }
}, {
  "key": "totals",
  "tool_name": "google_analytics_run_report",
  "args": {
    "metrics": ["sessions", "totalUsers"], "dimensions": [],
    "date_ranges": [{ "start_date": "7daysAgo", "end_date": "yesterday" }]
  },
  "switch": { "label": "Period", "default": "week", "options": [
    { "value": "week", "label": "7 days", "args": {} },
    { "value": "month", "label": "28 days", "args": {
      "date_ranges": [{ "start_date": "28daysAgo", "end_date": "yesterday" }] } }
  ] }
}]
```

```html
<div class="pw-stack">
  <div class="pw-row between">
    <span class="pw-caption pw-hide-small" id="dates"></span>
    <div id="period"></div>
  </div>
  <div class="pw-grid">
    <div class="pw-stack">
      <span class="pw-label">Sessions</span>
      <span class="pw-value" id="sessions"></span>
    </div>
    <div class="pw-stack">
      <span class="pw-label">Users</span>
      <span class="pw-value" id="users"></span>
    </div>
  </div>
  <div class="pw-chart pw-only-large" id="days"></div>
  <div class="pw-empty pw-only-large" id="empty"></div>
</div>
<script>
  app.ready(function () {
    app.switch("#period", ["daily", "totals"])
    app.onData("totals", function (data) {
      var row = data.rows[0] || { sessions: 0, totalUsers: 0 }
      app.text("#sessions", app.format.number(row.sessions))
      app.text("#users", app.format.number(row.totalUsers))
    })
    app.onData("daily", function (data) {
      var days = data.rows.map(function (row) {
        var day = row.date.replace(/(\d{4})(\d\d)(\d\d)/, "$1-$2-$3")
        return { label: app.format.date(day, "short"), value: row.sessions, day: day }
      })
      app.text("#dates", days.length
        ? app.format.date(days[0].day) + " to " + app.format.date(days[days.length - 1].day)
        : "")
      app.chart.bars("#days", days, { label: "Sessions each day in the period" })
      app.text("#empty", days.length ? "" : "No visits in this period")
    })
  })
</script>
```

Both reports give `data` with `rows`. A row holds the fields its source asks for:

```json
{ "rows": [{ "date": "20260302", "sessions": 1510, "totalUsers": 1204 }] }
```

## When a widget is the wrong answer

- A report, a long table, or anything to read through: make an artifact.
- A full interactive chart: use `build_chart` in the conversation.
