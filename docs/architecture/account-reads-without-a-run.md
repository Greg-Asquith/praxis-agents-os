# Account reads without a run

- **Status:** Implemented for Home widgets and for HTML Artifacts, in
  `apps/api/services/integrations/account_reads/`. See "How the code differs" for what changed in the build.
- **Rule:** Code that adds or changes such a read cites the section it
  implements. Record any deviation in this note in the same pull request.

## Why this exists

A widget on Home can show figures from a connected account, such as last week's
sessions. The figures load when a person opens Home. No agent is working then,
so there is no run, conversation, or model call.

Every other tool call goes through `runtime/dispatch.py`, which needs a run.
This note says how a read with no run keeps the same protections. It covers
reads only. A change to a connected account always needs a run.

An HTML Artifact can declare the same reads, and they load when a person opens
it. Everything here holds for one, with the differences this note names. See
[Artifacts that use tools](artifacts-that-use-tools.md).

## What a widget can ask for

An agent declares each data source when it saves the widget: one read tool, its
arguments, one account, and how old a saved answer can get. The declaration is
fixed with that version.

The widget's script sends a source's key, and the value of a declared choice if
the source has one. It never sends a tool, an argument, or an account. The app
makes the request, so the script holds no session or credential.

## One entry point

One service function makes every read with no run. The Home data route and the
Artifact data route call it, and so does the check that runs each source once
when an agent saves a widget or an Artifact. Nothing else can.

Every tool that reads a connected account and can run without approval can be
read this way. The tool's definition works this out. A tool can't be read this
way if it:

- makes a change, or its binding needs write access
- can't run without approval
- has no connected account

A read tool must work with no run, agent, or conversation. One that reaches for
them fails as a fault in the tool, and the agent is told not to try it again.

## Who it runs as

The read runs as the person looking at Home, with their own access. A widget is
never a principal, and the person who built it lends nobody their access.

The read carries a principal of its own: the person, the workspace, the agent
that saved the source, and the widget, version, and key. Code that records or
authorises the read takes that object, not a run set to `None`.

## Checks on every read

These run in order, and the first failure ends the read:

1. The person is an active member of the workspace. Every role can read.
2. The widget is visible in that workspace, the version is the current one, and
   that version declares the key and the choice.
3. The widget is on the person's Home, which is the workspace default until they
   change it. An HTML Artifact has its own check here: it is a workspace
   Artifact, which every member can open, and never one shared with every
   workspace.
4. The agent that saved the source is active and still has the tool. For a
   restored version, this is the agent that saved the original.
5. The workspace allows the tool, and the tool's policy for that agent is
   automatic. A tool that an admin turns off or sets to approval stops here.
6. The person can use the account, through `resolve_active_context_targets`.
   Another account is never used in its place.

A saved answer is looked up only after all six. It can't be a way around access.

## Consent

Adding a widget to Home is the consent to its reads. There is no separate
**Allow** step, because a read changes nothing, runs with the person's own
access, and shows its result only to them.

- The card lists what the widget reads, in plain words, beside **Add To Home**.
  The widget's menu on Home shows the same list.
- If an agent changes what a widget reads, the new version reads for everyone
  who has it on Home, within each person's own access. The list changes with it.
- In a conversation, the card of the call that saved the widget shows it with
  data to the person who owns that run.

An owner or admin can set the widgets that members start with. For a member who
hasn't changed their Home, that choice stands in for adding the widget. This is
an exception to the consent above, and these rules limit it:

- Each read still runs as the member, with their own access and daily limit, and
  only they see the result. The admin who set the default lends no access.
- The menu of each widget lists what it reads, and the member can remove it.
- Each change to the default writes a workspace audit event with the widgets
  before and after.

Opening an HTML Artifact is the consent to its reads, for the same reasons.
The Artifact is marked **Live**, and **What This Uses** under it lists what it
reads. If an agent changes the reads, the next person who opens it gets the new
ones, within their own access.

This holds for reads only. An action from a page needs approval each time.

## Saved answers

An answer is saved for a widget, source, choice, and connection. Two people who
read through the same connection share it, because each has passed the checks
above. Two connections to the same account never share one. An answer read
through a person's own connection is saved with that person on it, and
row-level security shows it to nobody else.

While a saved answer is recent enough, it is returned with no call to the
provider. If a read fails, the last answer is returned and marked out of date.

## Limits

| Limit | Rule |
| --- | --- |
| Time | 30 seconds, or the tool's own limit if that is shorter |
| Size | `WIDGET_DATA_MAX_BYTES`. A larger answer fails; it is never cut short or saved as a dataset |
| Reads each day | `WIDGET_DATA_DAILY_READ_LIMIT` for each person in a workspace, across widgets and Artifacts. The check when one is saved counts too |
| At the same time | One call for each saved answer. Other viewers wait for it |

The count is committed before the provider is called, so a failed read still
counts. No database transaction is open during the call. The read has a
database session of its own, so a failure in it can't affect the request.

## Audit

Each provider call writes one integration audit event, whether it succeeds or
fails. The person is the actor. The event names the tool, the account, the
widget, the version, and the key, and has no run. It never holds the arguments'
values or the provider's text.

`services/integrations/operations.py` records it, as it does for a run. If an
operation that makes a change starts without a run, it raises before anything
reaches the provider. An answer that comes from storage writes no event.

## Compared with dispatch

| Dispatch | A read with no run |
| --- | --- |
| Role check | Check 1 |
| Run envelope | Reads only, by registration |
| Tool policy and approval | Checks 4 and 5. Anything but automatic is refused |
| Active context | Check 6, for the one account the source names |
| Argument validation | The tool's own input model, on each read |
| Result limits | The size limit. No preview, because no model reads the answer |
| Audit | One integration event for each call |
| Untrusted content | The script gets plain values. The frame is the boundary |

## The frame is part of the boundary

The script that receives the answer is written by an agent, and text the agent
read can shape it. The frame must therefore have no way to send data out. The
[threat model](threat-model.md#widgets) lists the controls and what is left.

The app gives account data only to a widget in a browser that supports Trusted
Types, because the block in browsers without `Connection-Allowlist` depends on
it. In any other browser, the widget says that the browser is too old.

## How the code differs

- **A restored version.** Each source keeps the ID of the agent that declared it.
  The code doesn't trace a restored version back to the original. This also
  covers one agent editing the content of a widget another agent's source feeds.
- **The check when a widget is saved** runs inside an agent's tool call. The
  read has its own session with no open transaction, but the run's session stays
  open around it, as it does for every tool. Check 3 doesn't apply, because the
  widget doesn't exist yet or is being changed. The answers aren't saved.
- **No open transaction.** The read's session commits after each statement. A
  tool looks up its credential between provider requests, so there is no single
  point at which to end the transaction.
- **One call at a time** holds within one API process.
- **The audit event** also leaves out the provider's reference and the operation
  detail that a run's event has, because they can repeat an argument.

## Out of scope

- Any change to a connected account.
- A read while nobody has Home or the Artifact open.
- A read by an agent, a schedule, or a service of its own. Those have runs.
- Tools with no connected account. They expect a conversation and files, so
  a source on one is
  [read through a run](artifacts-that-use-tools.md#reads-through-a-run).
