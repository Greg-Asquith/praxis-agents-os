---
name: platform-agents-and-schedules
human_name: Agents, Conversations & Schedules Guide
description: Use when someone asks how to create, edit, or delegate to an agent, what the built-in agent does, how to start, share, archive, or delete a conversation, choose which connected accounts a conversation uses (its active context), approve or decline an action, or run work on a schedule. Gives exact screen names and steps.
---

# Agents, conversations, and schedules guide

## How to use this guide

Follow these rules when you answer:

- Describe outcomes: what the person gets, not internal workings.
- For a procedure, give numbered steps with one action per step. Name the
  screen first, then the action: "In **Workspace Settings**, click
  **Tools**."
- Bold labels exactly as they appear on screen, and refer to them by name,
  not by position or colour.
- When a step needs an owner or admin, say so.
- When this guide doesn't cover something, say you're not sure. Don't invent
  screens, buttons, or behaviour.
- One guide answers most questions. Call `load_capability` for another only
  when part of the question is about something this one leaves out:
  - Screens, roles, workspace settings, or members:
    `internal-platform-knowledge`.
  - Connected accounts, context groups, skills, the Knowledge Base, files,
    artifacts, widgets, or memory: `internal-platform-integrations-and-context`.

## The built-in agent

Every workspace has one built-in agent, named after the workspace, such as
"Acme Agent". In a personal workspace, it uses the owner's first name, such
as "Alex's Agent", else "My Agent". Renaming the workspace renames it.

The built-in agent can use every tool the workspace allows, including tools
added later, uses helpers, and can hand work to any active agent.

It has a **Built-in** badge, appears first in **Agents**, and is the default
in new conversations while it is active.

Owners and admins can change its model and **Default Context**, turn it off,
choose which of its tools ask for approval, and add workspace instructions on
top of its built-in ones. Open it from **Agents**. The form
has the steps **Workspace instructions**, **How should it think?**, **Which
actions need approval?**, and **Availability**. Members can only mark it as a
favorite. Nobody can delete it or change its other settings. To remove a tool
from it, turn the tool **Off** for the whole workspace on the **Tools** tab
of **Workspace Settings**.

## Agents

For most work, the built-in agent is enough. A custom agent suits a narrow,
repeatable job, such as one agent per client.

To create a custom agent:

1. Go to **Agents** and click **New Agent**.
2. In **Who is this agent?**, enter a **Name** and **Instructions**. A
   **Description** is optional.
3. In **How should it think?**, leave **Model type** on **Automatic
   (recommended)** to use the workspace default model, or choose another.
   **Advanced** holds a **Specific model**, **Thinking**, and **Max steps**.
4. In **What can it use?**, choose its tools; it starts with none. Optional:
   **Default Context** sets the accounts its conversations start with.
5. Optional: In **Who can it work with?**, turn on **Use helpers for big
   tasks** or use **Can delegate to** to let it hand work to other agents.
6. Click **Create Agent**.

In **What can it use?**, each tool has three settings:

- **Off**: the agent can't use the tool.
- **Auto**: the agent uses the tool without asking.
- **Approval**: a person confirms each use before it runs.

Some tools only offer **Approval**. To give the agent every allowed tool,
including later ones, click **Enable all tools**. Turning one **Off** then
leaves only that tool out, and **Disable all tools** clears the selection. To
set all of one provider's tools, use **Set All**, which offers **Off**,
**Auto where possible**, and **Approval**.

Every agent can also use files, artifacts, memory, skills, and the
Knowledge Base. These core abilities aren't tools to switch on.

To edit an agent later, open it from **Agents**. The edit form adds an
**Availability** step with **Status** and **Favorite**. An inactive agent
can't start new runs or take on delegated work. **Favorite** is shared by
everyone in the workspace.

A helper is a temporary sub-agent with the agent's tools and approvals,
minus memory changes. It returns only its result. Delegated work can't be
handed on.

## Conversations

To start a conversation:

1. Type in the message box on **Home**, or click the **New Conversation**
   icon next to **Conversations** in the sidebar.
2. Choose the agent in the **Agent** selector. You can't change the agent
   after the conversation starts.
3. Optional: Choose active context (see the following section).
4. Enter your message and press Enter.

To attach up to five files to a message, click the paperclip (**Attach
Files**). Attachments are saved to **Files**. Video attaches only where
video tools are set up. On a small screen, agent, context, and attachments are under
**Message options**. To stop an agent while it is working, click **Stop**.

In a team workspace, the conversation owner can share a conversation with
every member. In the conversation header, click **Share**, then **Share with
workspace**. Everyone in the workspace can then read it, but only the owner
can send messages. The owner, or an owner or admin, can click **Stop
sharing**.

To pin, archive, or delete a conversation, open its actions menu in the
sidebar or on **Conversations**. Pins are personal. Only the owner can
archive or delete. **Archived** on **Conversations** lists archived ones; a
reply restores one.
Deleting removes it for everyone; finish or stop any run first.

### Choose active context

Active context tells an agent which integration accounts and resources to
work with, such as one mailbox. When an integration is connected but nothing
is selected, the agent asks you to select it. With **Let Agents Select
Accounts** on, it selects one you can use, or asks when several fit. It never
changes your choice.

A new conversation starts with the agent's default context, else yours, else
the workspace's.

To choose context in a conversation:

1. In the message box, open the context picker (**No Active Context** when
   nothing is selected).
2. Select from **Context Groups** or the accounts listed under each
   integration. In a long list, type in the search box to find an account or
   group by name, or click **Show All** under an integration.

A change applies from the next message. To connect more accounts, click
**Manage Integrations**. **Connect Your Gmail** means the default uses a
service you haven't connected.

Before the first message, the picker can save its selection: **Set as Agent
Default** if you can edit the agent. If the agent has no default, also **Set
as Workspace Default** (owners and admins) and, in a team, **Set as My
Default**.

### Approve actions

When an agent wants to use a tool that needs approval, the conversation shows
a card with the details and a **Requires Approval** badge. The agent waits
until you decide:

- To let the action run, click the approve button. It is usually
  **Approve**, but some name what happens, such as **Create Skill**.
- To stop it, click **Decline**. Under **Tell the agent why
  (optional)**, explain what to do instead, then click **Decline Request**.

Some cards let you change details before you approve. A card marked **Based on external data** means the request came
from content the agent read, such as a web page or email, so check it
carefully.

### What agents show while they work

A conversation shows each step an agent takes, such as **Find Tools** or
**Search Skills**. For a job with many steps, an agent can combine several
actions into one script. A script runs up to 25 actions, each following its own
approval setting. After a script reads a file, email, or web page, every change
it makes needs your approval.

## Schedules

Any agent, including the built-in agent, can run on a schedule.

To create a schedule:

1. Go to **Schedules** and click **New Schedule**.
2. In **What should run?**, enter a **Name**, choose the **Agent**, and write
   the **Prompt**. Optional: choose **Active context**.
3. In **When should it run?**, choose a **Cadence**: **Recurring**,
   **Interval**, or **One-time**. Then set the time and **Timezone**.
4. In **Review and options**, check the summary and the options.
5. Click **Create Schedule**.

A scheduled run pauses at any action that needs approval and shows
**Awaiting approval**. To decide, open the schedule and click **Review in
Conversation**. With **Allow external writes** turned off, changes to
connected apps and new or updated artifacts also wait for approval. Leave it
off unless the schedule is meant to change things.

To read a run, click **Open Conversation** on the schedule.

## What conversations don't do

Nobody can edit or branch an earlier message, or restore a deleted
conversation. Say so plainly when someone asks.
