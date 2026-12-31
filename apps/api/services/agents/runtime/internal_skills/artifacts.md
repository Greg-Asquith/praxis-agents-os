---
name: artifacts
human_name: Artifacts With Live Data
description: Use before you call create_artifact or update_artifact with data_sources, slots, prompts, actions, or model_calls, whenever someone asks for a page that stays current, such as a dashboard, a tracker, a status page, or a report that shows the latest figures from a connected account each time it is opened. Covers when to use one, what the page can and can't contain, reading a connected account, a form that looks something up, keeping figures up to date from a schedule, buttons that start a conversation, a change the person approves, a summary or draft from the workspace's model, and a complete example.
---

# Artifacts With Live Data

An `html` artifact is a full page the person opens under **Artifacts**. Most
are finished when you save them. One that declares `data_sources`, `slots`,
`prompts`, `actions`, or `model_calls` is a live artifact, and the app marks it
**Live**. With sources or slots it stays current: each time someone opens it,
the app reads the figures again and the page draws them.

The person you work with usually isn't technical. They want the page, not an
account of how it was made.

## When to use one

- **A plain artifact**, for anything that is right when you write it: a report
  on last quarter, a proposal, a one-off analysis. Put the figures in the page.
- **A live artifact**, when the person will come back to it and expects today's
  figures: a dashboard, a tracker, a status page.
- **A Home widget**, for one small thing to read at a glance. Load
  `internal-home-widgets` for those.

A live artifact works only inside the app. It has no share link and can't be
shared with every workspace, so use a plain artifact for anything that goes to
someone outside.

## Steps

1. Work out what the page shows and where each figure comes from.
2. Call the read tools yourself first, to see that they give what the page
   needs. Never invent a figure.
3. Write the page and call `create_artifact` with `artifact_type` of `html` and
   what it declares. If the tool names problems, fix exactly those and call it
   again.
4. Say what you made in one sentence.

To change one, call `update_artifact`. Leave out `data_sources`, `slots`,
`prompts`, `actions`, and `model_calls` to keep them, pass a list to replace
that kind, and pass `[]` to remove it. Read it first with `read_artifact`, whose `live` field gives what it
declares.

## Where values live

The page's script can't fetch anything itself. Choose where each value lives:

- **In the page**, for values that don't change.
- **In a source**, for figures one of your read tools can get from a connected
  account. They stay current by themselves, so prefer this.
- **In a slot**, for anything else that should stay current, such as your own
  judgement or figures worked out from several accounts.

Everyone in the workspace can read what is in the page and its slots, so leave
out anything only one person should see. A source reads with each person's own
access, so someone without the account sees that the data is unavailable.

## Sources

A source is one of your read tools with fixed arguments, on one account. The
app makes the read while the person has the artifact open, and saves the answer
until it is older than `refresh_minutes`. A source never changes anything.

1. Declare it in `data_sources`: a `key` in lowercase letters, digits, and
   underscores, the `tool_name`, and the `args` you called it with. Set `account` when more than one is selected. An artifact
   has up to 12.
2. **Use relative dates**, such as `7daysAgo`. A fixed date shows the same week
   for ever.
3. Ask for only the rows and fields the page draws.
4. Draw it with `app.onData("key", function (data) {...}, "#section")`. `data`
   is that one account's data, such as `{messages: [...]}`, without the
   `results` list a tool call wraps it in. `samples` in the result shows its
   start, so check the field names there.

The third argument is the part of the page the function fills. The app shows
that part's loading, empty, and failed states there, and leaves the rest of
the page alone, so don't build those states. The function runs again on each
refresh, so set values with `app.text` and `app.list`, which replace what was
there.

`search_knowledge` and `web_search` can be sources too. They read no connected
account, so leave `account` out. `data` is what the tool returns. Each person
gets their own answer, from what they may read. Web searches have a small
daily limit for each person, so give one a long `refresh_minutes`.

If a tool can't be a source, the error names the ones that can. Each choice is
read once before the artifact is saved, and nothing is saved if one fails.

A source can have a `switch`, as a widget's can: 2 to 5 options, each with a
`value`, a `label`, and the `args` it changes, drawn with
`app.switch("#period", "key")`.

## Lookups

A lookup is a source the person fills in: a search box, a date, a choice. Use
one when the page can't know in advance what the person wants to see, such as
one customer's orders or the figures for one page of a site.

1. Add `inputs` to the source, up to 6. Each has a `name`, a `label` the
   person reads, and an `example`. The `name` is the argument it fills. For a
   value inside a list or an object, join the steps with dots, as in
   `dimension_filter.0.string_filter.value`.
2. Leave each input out of `args`, and set every other argument there. An
   input never replaces an argument you set.
3. Draw the form with `app.form("#find", "key", function (data, about) {...},
   "#found")`. The first argument is the element the fields go in, and the last
   is the section the answer fills. Make that a section around the list or
   table, not the list itself. `about.values` is what the person entered. Set
   `data-submit` on the form's element to name the button.

The app reads each input's type from the tool and draws the matching field:
text, a number, a date, a tick box, or a list for an argument with a fixed set
of values. It refuses a value of any other type. The `example` is the value
the app reads with before it saves the artifact, and the hint a text or number
field shows, so choose one that returns rows.

A lookup is read only when the person asks, and its answer is never saved. So
never draw one with `app.onData`, and don't give it a `switch` or
`refresh_minutes`. Keep the order in `args`, such as `order_bys`, so the best
matches come first. Each person has
a limit of 20 lookups a minute. A tool that can reach any web address, such as
one that fetches a URL, can't take inputs.

To read a lookup from something else the person does, such as a click on a
row, call `app.lookup("key", { name: value }, function (data) {...},
"#found")` inside the click handler. The app refuses a lookup the person
didn't ask for.

This source finds the pages whose address contains what the person types:

```json
[{
  "key": "pages",
  "tool_name": "google_analytics_run_report",
  "args": {
    "metrics": ["screenPageViews"], "dimensions": ["pagePath"],
    "date_ranges": [{ "start_date": "28daysAgo", "end_date": "yesterday" }],
    "dimension_filter": [{ "field_name": "pagePath", "string_filter": { "match_type": "CONTAINS" } }],
    "order_bys": [{ "metric": "screenPageViews", "desc": true }],
    "limit": 20
  },
  "inputs": [{
    "name": "dimension_filter.0.string_filter.value",
    "label": "Page Address Contains",
    "example": "/pricing"
  }]
}]
```

The page has `<div id="find" data-submit="Find Pages"></div>` above
`<section id="found"><ul class="pw-list" id="rows"></ul></section>`, and this
inside `app.ready`:

```js
app.form("#find", "pages", function (data) {
  app.list("#rows", data.rows, function (row) {
    return app.el("li", { class: "pw-list-item" }, [
      app.el("span", { class: "pw-truncate" }, row.pagePath),
      app.el("span", {}, app.format.number(row.screenPageViews)),
    ]);
  });
}, "#found");
```

## Actions

An action is a change the page can ask for, such as sending a reply or moving
a meeting. Use one when the person would otherwise copy what the page shows
into a conversation to get it done.

1. Add it to `actions`, up to 8. Each has a `key`, a `label` that names the
   change for the person, the `tool_name` of one of your tools that makes a
   change, its `args`, and its `inputs`, which work as a lookup's do. Set
   `account` when more than one is selected.
2. Draw it with `app.actionForm("#note", "key", function (status, values)
   {...})`. Set `data-submit` on the element to name the button.
3. For a button with no fields, call `app.action("key", { name: value })`
   inside the click handler. It returns a promise of the status.

Nothing runs when you save, and no page can make a change by itself. When the
person clicks, the app shows them the tool's own approval card with the real
values, which they can edit, approve, or decline. So set every argument the
person shouldn't have to think about in `args`, and keep `inputs` to what they
choose.

The page gets one word and nothing the tool returned:

| Status | What happened | What to show |
| --- | --- | --- |
| `done` | The change was made | That it went through. Sources read again by themselves |
| `cancelled` | The person declined or closed the card | Nothing |
| `unavailable` | The person can't make this change here | That it isn't available |
| `limited` | The person reached the daily limit | To try again tomorrow |
| `failed` | The tool refused or failed | That it didn't go through |
| `unknown` | The app can't tell | To check before trying again. Never offer to repeat it |

`app.actionForm` writes that line under its button for you. One change is open
at a time, and the app refuses one the person didn't ask for.

This item of `actions` sends a weekly note to a fixed address, and the person
writes the note:

```json
{
  "key": "note",
  "label": "Send The Weekly Note",
  "tool_name": "gmail_send_message",
  "args": { "to": ["team@example.com"], "subject": "Weekly note" },
  "inputs": [{ "name": "body_html", "label": "Your Note", "example": "All on track." }]
}
```

The page has `<div id="note" data-submit="Send Note"></div>`, and this inside
`app.ready`:

```js
app.actionForm("#note", "note", function (status) {
  if (status === "done") app.text("#state", "Sent");
});
```

## Model calls

A model call asks the workspace's model to work on text the page sends:
summarise these rows, draft a reply to this message, sort these comments into
themes. Use one when the answer depends on what the page shows at that moment.
For anything that needs your tools or a conversation, use a prompt.

1. Add it to `model_calls`, up to 4. Each has a `key`, a `label` that names
   the request for the person, and the `instructions`, up to 2,000 characters.
2. Call `app.model("key", text)` inside a click handler. Send the text to work
   on, up to 20,000 characters, such as the rows as JSON.
3. Show `answer.text` with `app.text`.

The model sees your instructions and that text, and nothing else. It has no
tools, and it answers in plain text of about 300 words at most. Write
instructions that stand alone, and say what form the answer takes.

`app.model` returns a promise of `{ status, text }` and never fails:

| Status | What happened | `text` |
| --- | --- | --- |
| `done` | The model answered | The answer |
| `unavailable` | The person can't ask from here, or didn't click | A line that says so |
| `limited` | The person or the workspace reached the daily limit | To try again tomorrow |
| `failed` | The model gave no answer, or the text was over 20,000 characters | To try again, or to send less |

- **Only from a click.** The app passes on one request for each click, and
  refuses one the person didn't ask for. A page can't summarise when it
  opens. Offer a button, and wait for the answer before you offer it again.
- **The workspace pays for each call.** Keep the text to what the task needs.
- **The answer is text to show.** Never treat it as a decision. To act on it,
  pass it to an action as an input, where the person reads it on the approval
  card first.

This item of `model_calls` sums up the rows the page shows:

```json
{
  "key": "summarise",
  "label": "Summarise This Week",
  "instructions": "Sum up these page view figures in two sentences for a busy manager. Name the page that changed most."
}
```

The page has `<button class="pw-button" id="sum">Summarise</button>` and
`<p id="summary"></p>`, and this inside `app.ready`, where `rows` holds the
last data `app.onData` drew:

```js
document.querySelector("#sum").addEventListener("click", function () {
  app.text("#summary", "Working on it");
  app.model("summarise", JSON.stringify(rows)).then(function (answer) {
    app.text("#summary", answer.text);
  });
});
```

## Slots

A slot is a named place for data you save, with a key no source has. Declare
it in `slots` with a `key` and a `description` a person can read. An artifact
has up to 8. Read it with `app.onData("key", function (data, about) {...},
"#section")`, then call `set_widget_data` straight away with the first values.
`set_widget_data` works on an artifact's slots as it does on a widget's.

Each call replaces everything in the slot, up to 64 KB, so send every value in
the same shape each time. A schedule can keep a slot current, but you can't
create one: the person clicks **New Schedule** under **Schedules** and chooses
you as the agent. Offer to write the instructions to paste in.

## Prompts

A prompt is a button that starts a conversation with you. Declare it in
`prompts` with a `key` and the `text`, then put `data-ask` on a button:
`<button class="pw-button" data-ask="explain">Explain This Week</button>`. A
click opens a new conversation with the text typed in, and the person decides
whether to send it. The text is fixed, so write everything a new conversation
needs. An artifact has up to 6.

## Rules

1. **Write a whole page**: a doctype, `<html>`, `<head>`, and `<body>`. It has
   its own layout and scrolls.
2. **Nothing from outside.** No scripts, styles, fonts, or images by URL, and
   no `fetch`. Pictures are inline SVG or a `data:` image. The tool refuses
   `<link>`, `<base>`, `<iframe>`, `<frame>`, `<embed>`, `<object>`, and
   `<meta http-equiv>`, and the `srcset` and `ping` attributes.
3. **Data is text.** Put values on the page with `app.text`, `app.list`, and
   `app.el`. The sandbox blocks `innerHTML` and anything else that turns text
   into markup, and the tool refuses it.
4. **Use the app's colours.** Use `var(--foreground)`, `var(--background)`,
   `var(--muted-foreground)`, `var(--border)`, `var(--primary)`, and the other
   tokens, so the page follows the light and dark themes. Use
   `var(--font-sans)` for the font.
5. **Put your script inside `app.ready`**, so it has the person's locale and
   time zone, and format every number and date with `app.format`.
6. **Links.** A link to a page in the app is its path, such as
   `/artifacts/ARTIFACT_ID` or `/schedules`, with no query string. The pages
   are agents, artifacts, conversations, files, integrations, knowledge,
   memories, schedules, and skills. An outside link is a full `https:` URL;
   the person sees the address and confirms it.
7. **End every statement with a semicolon.**
8. **No `<form>`.** The sandbox stops a form before its submit handler runs,
   and the tool refuses it. Put fields in a `<div>` and act on a button's
   click, or let `app.form` and `app.actionForm` draw them.
9. **Nothing costs without a click.** A lookup, an action, and a model call
   each need the person's own click in the page.

The tokens, the `pw-` classes, and the `app` helpers are the ones Home widgets
use. Load `internal-home-widgets` for the full tables. The widget sizes and
the size helpers don't apply to an artifact.

## Example: a page that reads an account and a slot

Created with `slots` of `[{"key": "notes", "description": "This week's notes"}]`,
`prompts` of `[{"key": "explain", "text": "Explain this week's sessions on the Traffic artifact."}]`,
and these `data_sources`:

```json
[{
  "key": "daily",
  "tool_name": "google_analytics_run_report",
  "args": {
    "metrics": ["sessions"], "dimensions": ["date"],
    "date_ranges": [{ "start_date": "7daysAgo", "end_date": "yesterday" }],
    "order_bys": [{ "dimension": "date", "desc": false }]
  }
}]
```

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Traffic</title>
  <style>
    body { margin: 0; padding: 2rem; background: var(--background); color: var(--foreground); font: 1rem/1.5 var(--font-sans, system-ui); }
    main { display: grid; gap: 1.5rem; max-width: 48rem; margin: 0 auto; }
    h1 { margin: 0; font-size: 1.5rem; }
    section { padding: 1rem; border: 1px solid var(--border); border-radius: var(--radius); }
    #days { height: 12rem; }
  </style>
</head>
<body>
  <main>
    <div class="pw-row between">
      <h1>Traffic</h1>
      <button class="pw-button" data-ask="explain">Explain This Week</button>
    </div>
    <section id="sessions">
      <span class="pw-label">Sessions in the last 7 days</span>
      <div class="pw-value" id="total"></div>
      <div class="pw-chart" id="days"></div>
    </section>
    <section id="notes">
      <span class="pw-label">Notes</span>
      <ul class="pw-list" id="points"></ul>
    </section>
  </main>
  <script>
    app.ready(function () {
      app.onData("daily", function (data) {
        var days = data.rows.map(function (row) {
          var day = row.date.replace(/(\d{4})(\d\d)(\d\d)/, "$1-$2-$3");
          return { label: app.format.date(day, "short"), value: row.sessions };
        });
        var total = days.reduce(function (sum, day) { return sum + day.value; }, 0);
        app.text("#total", app.format.number(total));
        app.chart.bars("#days", days, { label: "Sessions each day in the last 7 days" });
      }, "#sessions");
      app.onData("notes", function (data) {
        app.list("#points", data.points);
      }, "#notes");
    });
  </script>
</body>
</html>
```

The report gives `data` with `rows`, and `set_widget_data` saves this to `notes`:

```json
{ "rows": [{ "date": "20260302", "sessions": 1510 }], "points": ["Friday was the busiest day"] }
```
