# Artifacts that use tools

- **Status:** Every section is implemented; see
  [Artifacts that show live data](../implementation/artifacts.md). Each
  section names the part that implements it.
- **Rule:** Code that adds or changes one of these abilities cites the section
  it implements. Record any deviation in this note in the same pull request.
- **Builds on:** [account reads without a run](account-reads-without-a-run.md),
  which Home widgets use. This note covers what differs for an Artifact.

## Why this exists

An agent can build an HTML Artifact that is more than a fixed document: a
dashboard that reads a connected account each time a person opens it, a
tracker with a button that makes a change, or a view that asks a model to
summarise what it shows.

The script in such an Artifact is written by an agent, and text the agent
read can shape it. This note says how the Artifact gets each ability without
the script gaining any authority of its own.

## What an Artifact can declare

An Artifact that uses tools is an `html` Artifact whose current version has
settings. The agent declares every ability when it saves the version, and the
declaration is fixed with that version.

| Ability | What is declared | Part |
| --- | --- | --- |
| Data source | One read tool, its arguments, one account, and how old a saved answer can get. The rules are a widget source's. | Reads |
| Data source on a tool with no account | One read tool cleared for it, such as a Knowledge Base search, and its arguments | Reads through a run |
| Lookup | A data source with inputs that the Artifact fills in on each call | Lookups |
| Slot | A named place for data an agent saves later | Reads |
| Prompt | A fixed message that a button types into a new conversation | Reads |
| Action | One tool that makes a change, its fixed arguments, the inputs the Artifact fills in, and one account | Actions |
| Model call | Fixed instructions of up to 2,000 characters | Model calls |

An Artifact can declare up to 12 data sources, 8 slots, 6 prompts, 8 actions,
and 4 model calls. A Home widget can declare a data source on a tool with no
account. It can't declare a lookup, an action, or a model call.

The script sends a key. For a lookup or an action it also sends a value for
each declared input, and for a model call it sends text. It never sends a tool, an account,
or an argument that the version fixed.

## What an Artifact never gets

- A credential, a session, or a cookie. The app makes every request.
- A network path. The served policy refuses every connection the document
  starts; see [serving](#serving).
- Another person's access. Every read, change, and model call runs as the
  person looking.
- A way to approve. Approval cards are drawn by the app, outside the frame.
- More than a status from an action, or more than text from a model call.
- A provider's error text.

## Who it runs for

Everything runs as the person who has the Artifact open, with their own
access to the account. The Artifact is never a principal, and the person who
built it lends nobody their access.

Each data source and action keeps the ID of the agent that declared it. That
agent must still be active, still have the tool, and still be allowed it by
the workspace. A read needs the tool's policy to be automatic.

## Consent

Opening the Artifact in the app is the consent to its reads. There is no
separate **Allow** step, for the reason a widget has none: a read changes
nothing, runs with the person's own access, and shows its result only to
them.

- The Artifact's page lists what it reads, what it can change, and what it
  asks a model, in plain words, under the preview.
- The Artifacts list draws each Artifact without scripts, so looking at the
  list reads nothing.
- If an agent changes what an Artifact reads, the new version reads for the
  next person who opens it, within that person's own access.

A change is never covered by this consent. Each one waits for the person on
the tool's own approval card. A model call needs the person's click and an
editing role, and counts against two limits.

## Serving

Implemented, in `serve_artifact_version.py`, `render_artifact_page.py`, and
`validate_artifact_document.py`.

A version with settings is served under the widget's policy, not the wider
one a plain HTML Artifact gets:

- `sandbox allow-scripts` alone, `default-src 'none'`, and
  `connect-src 'none'`.
- `Connection-Allowlist: ()`, which refuses every connection the document
  starts.
- Trusted Types with no policy allowed, so a script can't turn text into
  markup.
- The design kit, added straight after the doctype, with the kit's sandbox
  script first.

The policy follows the version, not the Artifact. An older version with
settings gets the same policy, and a version without settings is a plain HTML
Artifact again.

The document is a full page with its own markup, so it is checked when it is
saved, as a widget is. A version with settings can't contain `<base>`,
`<link>`, a frame, `<embed>`, `<object>`, or `<meta http-equiv>`, or a call
that turns text into markup. A check in headless Chrome 159 found that each
of those tags starts a connection in a browser that doesn't read
`Connection-Allowlist`.

Such an Artifact has no share link and can't be published to every
workspace: a visitor has no account to read with. It gets data only inside
the app's frame. Opened on its own, it has no port, so it shows no data.

## Reads

Implemented, in `services/artifacts/get_artifact_data.py`. It uses the read
path that widgets use.

A read follows [the checks on every read](account-reads-without-a-run.md#checks-on-every-read)
with one difference. A widget must be on the person's Home. An Artifact must
be a workspace Artifact that the person can open, and the version must be the
current one.

Saved answers, the size and time limits, the daily limit, and the audit event
are the widget's. A widget read and an Artifact read count against the same
daily limit for each person.

This path covers a data source that reads a connected account through a tool
cleared for reads with no run.

## Reads through a run

Implemented, in `services/artifacts/widgets/read_source.py` and
`run_artifact_call.py`. A source with no account takes this path in a widget
and in an Artifact.

A read tool with no connected account, such as a Knowledge Base or web search,
expects a run, an agent, and a conversation. A data source on one runs as an
[Artifact run](#artifact-runs).

- A tool can be read this way only if its registration says so, with
  `run_read`. The code never works it out. `run_code` is refused by name.
  `search_knowledge` and `web_search` are registered.
- The agent that declared the source must still have the tool, and the tool
  must still need no approval. This is checked before a run starts.
- A metered tool, such as a web search, has a lower daily limit of its own,
  `WIDGET_DATA_DAILY_METERED_READ_LIMIT`. A metered read counts against the
  shared daily limit too.
- The answer depends on who asked. It is saved for that person and never
  shared.
- A read that would wait for approval is cancelled, and the script gets
  "unavailable". No card is shown for a read.
- A result over the size limit fails. It is never cut short or saved as a
  dataset.
- The check an agent's tool makes before it saves a source is a read through
  a run too. Its answer goes to the agent and is not saved.

## Lookups

Implemented, in `services/artifacts/widgets/input_types.py` and
`look_up_source.py`.

A lookup is a data source with up to six inputs. The Artifact passes a value
for each on every call, for example a name typed into a box.

- **Types come from the tool.** The agent gives each input a name, a label,
  and an example value. The type is read from the tool's own argument schema
  when the version is saved. An input can never name an argument that the
  version fixed. The example is the value the check before saving reads with.
- **The server checks every value** against its input's type on every call.
  It refuses a value of another type, an undeclared name, and any value for a
  source that declares no inputs.
- **Never saved.** A lookup is read on each call. It has no saved answer.
- **Only after the person acts.** The app passes a lookup on only while the
  frame has the person's own action, three at a time for each open Artifact.
  The server can't see a click, so its rule is a limit: 20 lookups a minute
  for each person in a workspace. A lookup also counts against the daily
  read limits.
- **Never for a tool that can reach any web address.** Such a tool can't
  take inputs. Saving one is refused, and so is the read. An Artifact that
  holds private data could otherwise send it out as a query.

**Deviation.** This note first had the app show the values and wait for
**Look Up** for a tool that can reach an address of the caller's choosing.
No tool that can be a source can do that, so the refusal replaced the
confirmation. If such a tool is ever cleared as a source, its lookups need
that confirmation first.

A lookup on a connected account takes the direct path. Any other lookup is a
read through a run.

## Actions

Implemented in `services/artifacts/run_artifact_action.py` and
`services/artifacts/get_artifact_action.py`.

An action is one tool call that makes a change. Any tool that makes a change
and can ask for approval can be an action.

1. The script asks for an action by key, with a value for each input.
2. The app passes the request on only after the person's own click inside
   the frame, and only while no other change is open.
3. The server requires an editing role, the current version, a declared key,
   and values of the declared types. For a tool bound to an account, it
   requires write access to that one account as the person. It applies a
   daily limit for each person, and accepts a request ID once.
4. The server starts an [Artifact run](#artifact-runs), which stops at the
   tool's approval.
5. The app shows the tool's own approval card in a dialog over the Artifact.
   The card shows the real arguments, and the person can edit, approve, or
   decline, as in a conversation.
6. The script gets a status and nothing else: done, cancelled, unavailable,
   limited, failed, or unknown.

After the person approves, closing the dialog never cancels the run. If the
app can't read how the run ended, the script gets "unknown", so the Artifact
doesn't invite the person to repeat a change that may have been made. A run
that ends with no answer from the tool is "unknown" after an approval and
"cancelled" before one.

The approval and its decision go through the run's own routes, which answer
only the person the run belongs to. The card's own searches, previews, and
file views reach the run's hidden conversation for that person while the run
waits for approval, and a search only for the run's one tool. The route that reports the ending returns
a status and nothing the tool returned. When a change goes through, the
answers saved for the Artifact's sources are deleted, so the page reads
again.

## Artifact runs

Implemented in `services/agents/runtime/artifact_call.py` and
`services/artifacts/widgets/run_artifact_call.py`. A read through a run and
every action run as an agent run of their own. The call passes through tool
dispatch, so it gets the tool's role check, policy, approval card, and audit
record with no code for each tool. No route calls a tool that makes a change
directly.

| | Conversation run | Artifact run |
| --- | --- | --- |
| Started by | A message, a schedule, a delegation, or an event | One read or one action request from an open Artifact or widget |
| Owner | The person who sent the message or owns the schedule | The person looking at the Artifact |
| Agent | The conversation's agent | The agent that declared the source or action |
| Model | The agent's language model | None. A scripted model emits the one declared call and ends the run |
| Tools | The agent's tools, found by search | The one declared tool, already loaded |
| Accounts | The conversation's active context | The one declared account |
| Policy for a change | The tool's policy | Always approval. A tool that can't ask is refused |
| Conversation | Listed and open to the person | Hidden: never listed, opened, replied to, pinned, archived, or shared, and left out of every count. The approval card's searches and previews reach it while the run waits |
| Memory, usage, and datasets | Recalled, metered, and saved | No recall, no usage event, and no dataset for a large result |
| Approval | Waits until the person decides | For an action, expires after 10 minutes, so a closed tab leaves nothing waiting. A read that would need one is cancelled |
| Afterwards | Kept as history | Removed by a retention sweep |

An Artifact run starts through the same admission path as any other run, with
a small limit for each person, so one Artifact can't hold every run slot. A
person has two Artifact runs under way at most. The rest wait their turn, and
a read that waits and runs for over a minute in all fails as timed out.

The run has the trigger `artifact`, and its conversation has the source
`artifact`. The sweep `artifacts.sweep_finished_artifact_runs` deletes the
conversation, its messages, and its run a day after the run ends. The same
sweep cancels an action whose approval has expired. The tool's audit record
stays.

## Model calls

Implemented in `services/artifacts/run_artifact_model_call.py`. A model call
runs the workspace's default model once, with the declared instructions, no
tools, and the Artifact's text marked as untrusted content. The script gets
the answer as text.

- The app passes a request on only after the person's own click inside the
  frame, one request for each click. An Artifact can't spend on load.
- The server requires an editing role, the current version, and a declared
  key.
- A daily limit applies for each person, and another for the workspace. The
  count is committed before the model is called, and no database transaction
  is open during the call.
- The output has a token limit, so the provider stops a long answer. The
  model thinks as little as it can, so the limit goes on the answer. An
  answer that reached the limit is a failure, and no part of it is shown.
- Usage is recorded under a purpose of its own, `artifact_model_call`, on the
  workspace's own provider account.
- A model error returns a status and nothing the provider said.

There is no **Allow** step. The click, the editing role, and the two limits
are the controls, and the Artifact's page lists each request and its
instructions. The server can't tell a click from a script, so its own rule is
the two limits.

## Untrusted content

Provider text reaches the script, and the script can ask for a change. A
message in a mailbox can therefore shape a request, for example the address
in an input. These controls apply:

- The tool, the fixed arguments, and the account can't change. Only declared
  inputs carry values, and the server checks each against its type.
- A request needs the person's click.
- The approval card shows the real values, is drawn outside the frame, and
  appears every time.
- A model call has no tools, and its answer returns to the Artifact as text.
  Text injected into a source can at most change what the Artifact shows or
  fill in an action that the person must still approve.

What remains:

- A person can approve a card they didn't read closely.
- An Artifact can word its own button to mislead. The card corrects this only
  for a person who reads it.
- An input can carry what the Artifact read elsewhere to a lookup's or an
  action's provider, as an agent with both tools can. An action's value is on
  the card. A lookup's value is not shown first, and a tool that can reach
  any web address can't be a lookup.
- A change that times out has an unknown result.

## Limits

Every limit is enforced on the server. The frame also limits how often a
script can ask, which protects the person from a noisy Artifact and isn't the
security boundary.

| Limit | Rule |
| --- | --- |
| Reads each day | Shared with widgets, for each person in a workspace |
| Metered reads each day | A lower limit of their own |
| Lookups | 20 a minute for each person in a workspace, and the daily read limits |
| Actions each day | `ARTIFACT_ACTION_DAILY_LIMIT` for each person in a workspace |
| Model calls each day | `ARTIFACT_MODEL_DAILY_CALL_LIMIT` for each person, and `ARTIFACT_MODEL_WORKSPACE_DAILY_CALL_LIMIT` for the workspace |
| Artifact runs at once | A small limit for each person, through run admission |
| A repeated action request | One run for each request ID |

## Out of scope

- A lookup, an action, or a model call in a Home widget.
- An Artifact that uses a tool its agent doesn't have.
- People outside the workspace, and share links.
- A change with no approval, whatever the tool's policy.
