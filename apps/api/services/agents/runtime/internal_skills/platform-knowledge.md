---
name: platform-knowledge
human_name: Platform Guide
description: Use when someone asks how the platform works, how to do something in the product, what a feature does, who can change a setting, where to find a screen, or where to keep information (skills, Knowledge Base, files, memory, artifacts). Covers agents, conversations, approvals, integrations, context, schedules, and workspace settings, with exact screen names and steps.
---

# Platform guide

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

## Find your way around

The sidebar has five main pages:

- **Home**: a message box to start a conversation, **Needs your
  attention** (approvals, failing schedules, and unread results),
  **Widgets**, and **Continue Conversations**.
- **Agents**: every agent in the workspace.
- **Context**: everything agents can draw on. It links to **Skills**,
  **Knowledge Base**, **Memory**, **Files**, **Artifacts**, and **Context
  Groups**.
- **Schedules**: work that agents run automatically.
- **Integrations**: connected accounts, such as Google or Microsoft.

The sidebar also lists your conversations. A shield icon means a
conversation needs approval and a dot means it has a result you haven't
read. The bell at the top lists your notifications, and the workspace
menu beside it switches workspace.
To open **Profile Settings**, **Workspaces**, or **Workspace Settings**,
click your name in the sidebar.

## Roles

Every member of a workspace has one of four roles:

- **Owner** and **Admin**: can do everything a member can. They also manage
  workspace settings, tools, the default model, invitations, and members,
  and they can change or delete anyone's schedule. They connect
  integrations that belong to the whole workspace, including those that use
  an API key or service account, create artifact share links, and view
  the **Audit Log**. Only an owner sees **Delete** for a team workspace.
- **Member**: can create and edit agents, skills, files, Knowledge Base
  documents, context groups, and artifacts, and can edit memories. Members
  can create schedules and change or delete their own. They can connect
  their own accounts for personal services, such as Gmail, and approve
  actions in their own conversations.
- **Read only**: can chat with agents and view agents, schedules, skills,
  files, the Knowledge Base, memory, and artifacts. Agents don't make
  changes on behalf of a read-only member.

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

## Integrations

To connect an account:

1. Go to **Integrations** and open the provider.
2. Click **Add Connection** and sign in, or reuse a key: **Use This Key**.
3. Choose which accounts or resources agents can use, then click **Save
   Selection**. Agents can't use a connection until you do.

New workspaces can copy pasted keys: **Use Connections From**.

After you disconnect an account, click **Remove** to take it off the list.

Services that belong to one person, such as Gmail, iCloud, Outlook,
and Notion, can be connected by any member. Services that belong to the
whole workspace, such as Google Ads, Google Analytics, Search Console, Meta
Ads, BigQuery, and Airtable, need an owner or admin. Integration tools only
work when a matching account is selected as active context.

### Context groups

A context group is a named bundle of accounts and resources, such as
everything for one client, selected in a conversation or schedule instead of
each resource.

To create a context group:

1. Go to **Integrations** and click **Context Groups**.
2. Click **New Group**.
3. Enter a **Name** and choose the **Resources**.
4. Click **Create Group**.

## Context

Most people only add skills and Knowledge Base documents; agents fill in
memory and create artifacts as they work.

### Which one should I use?

| You want to... | Use | Who adds it |
| --- | --- | --- |
| Teach agents how to do a task your way, such as a report format or a checklist | **Skills** | You, or an agent with your approval |
| Give agents facts to look up and quote, such as policies, pricing, or product details | **Knowledge Base** | You |
| Hand agents material to work on, such as a spreadsheet, a PDF, or images | **Files** | You or agents |
| Have agents remember preferences and decisions for next time | **Memory** | Agents, as they work |
| Keep and share a finished report or page | **Artifacts** | Agents |
| Tell agents which accounts to work in, such as one client's ad account | **Context Groups** | You |

How to tell them apart:

- **Skill or Knowledge Base?** A skill says *how* to do something. The
  Knowledge Base says *what is true*. "Write the weekly report with these
  four sections" is a skill. "Our refund window is 30 days" belongs in the
  Knowledge Base.
- **Knowledge Base or Files?** Put reference material agents should find
  on their own in the Knowledge Base; it is searched and quoted on every
  relevant task. Put material for a particular job in Files, or attach it to
  the message; agents open a file when it is attached or when you name it.
- **Memory or Knowledge Base?** Memory is what an agent picks up while
  working with you, such as "Sam prefers bullet points". Don't rely on it
  for facts that must be right. Put those in the Knowledge Base.
- **Memory or Skill?** Memory holds small facts and preferences. A skill
  holds a full procedure.
- **Artifact or File?** An artifact is a finished piece to read and share,
  such as a report, a page, a diagram, or a table. A file is working
  material to keep and reuse, such as data, notes, or a document to edit.

### Skills

You don't assign skills to agents: every agent searches skill names and
descriptions at the start of a task and follows one that fits, so say in the
description when to use it.

To create a skill:

1. Go to **Skills** and click **New Skill**.
2. In **What does this skill do?**, enter a **Name** and a **Description**
   that says when to use it.
3. In **How should it work?**, write the instructions.
4. Optional: In **Reference documents**, add up to 20 PDF, Word, text, or
   Markdown files that agents read after loading the skill.
5. Click **Create Skill**.

You can also ask any agent to write a skill. It asks about the task, drafts
the skill, and shows it to you for approval before saving. Agents can't
delete skills.

To stop agents using a skill without deleting it, open it and set
**Status** to **Inactive** under **Availability**.

**Make available to every workspace** shares the skill with every workspace
on this platform, including workspaces belonging to other organisations. It
can only be chosen when the skill is created, the skill can't have reference
documents, and only its creator can change it afterwards. A skill shared
this way shows a **Platform** badge.

### Knowledge Base

Agents search the Knowledge Base by meaning and by keyword before answering
questions it may cover, and they read the full document when a result looks
relevant. They can't change it.

To add a document, go to **Knowledge Base**, click **Add Document**, and
choose one:

- **Write Manually**: type or paste the content.
- **Add from URL**: import a web page. It refreshes automatically.
- **Upload Document**: add a file, then click **Upload and Add**.
- **Import from Notion** or **SharePoint**: add a page, file, or folder. It
  refreshes automatically. **Add New Files Automatically** also imports a
  folder's new files; stop it under **Synced Folders**.

A **Private** document is visible only to the person who added it and to
agents working for them. Making a document private can't be undone. The
**Shared** tab lists knowledge published for every workspace; use **Make a
workspace copy** to keep your own editable version.

### Files

**Files** holds documents, PDFs, spreadsheets, presentations, images,
videos, and audio. Click **Upload Files**, drag files onto the page, or
attach them to a message. Documents
and audio (MP3, M4A, WAV) can be up to 100 MB, images 10 MB, and videos
4 GB on Google Cloud or S3 storage (otherwise 100 MB) and 4 hours.
Use **New Folder** and **Move to Folder** to organise them.

Agents can read and change any workspace file. They edit and create Excel,
PowerPoint, and Word files, keeping their template and fonts; an edit saves a new version. **Edit Image** saves a new image.
New files go in a conversation folder; a video's clips and transcript go in
a folder named after it. Where video tools are set up, agents can
transcribe videos, find moments, answer questions, and cut captioned clips;
tick moments and click **Cut Clips**. These tools follow the settings on
the **Tools** tab.

You can rename, move, and delete files, but not edit their content
yourself. Content edits save versions that **Restore Version** brings back;
renames, moves, and deletions aren't versioned.

### Artifacts

Only agents create artifacts: reports, web pages, diagrams, and tables. To
change one, open it, click **Edit Artifact**, and **Save New Version**.
Earlier versions are kept to compare and **Restore**. You can't delete one.

A widget is a small view for **Home**, such as a countdown. Ask an agent
for one, then click **Add To Home** on its card.

Owners and admins can click **Create Share Link** to share the current
version outside the workspace. Choose an expiry (1, 7, or 30 days), and click
**Revoke Link** to end it early. The platform administrator must turn
sharing on first.

### Memory

Agents remember preferences, decisions, and project details across
conversations. They save memories as they work and learn from past
conversations. A memory comes up when it's relevant. For rules an agent must
always follow, use its instructions.

In **Memory**, **Shared** memories are visible to everyone in the
workspace and **Private** ones only to you. **Used By** says whether every
agent uses a memory or only the one that saved it. Each row says where it
came from, such as **Learned Automatically** or **Saved by Agent**. Click one
to see **Where This Came From** and its **History**, then **Edit** or
**Forget** it. **Bring Up Automatically** off keeps it searchable only.
Forgetting a workspace memory needs an owner or admin. They can also turn
off **Learn From Past Conversations** or **Use Memories Automatically** in
**Settings**.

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

## Workspace settings

In **Workspace Settings**, everyone sees **Details**, **Default Context**,
and **Members**, and all but read-only members see **Do Not Email**. Owners
and admins also see **Invitations**, **Tools**, **Classifiers**,
**AI Usage**, and **Audit Log**.

### Details

In **Details**, owners and admins can change the **Name**, **Icon**, and
**Default Large Language Model**, which agents without their own model use.
In a team workspace, **Conversations shared by default** shares new
conversations with all members. Click **Save Changes**.

### Default context

Here, owners and admins choose what new conversations and schedules start
with, then click **Save Default**, and can turn on **Let Agents Select
Accounts**. In a team workspace, **Personal Accounts** gives each person their
own account for a service such as Gmail, and anyone can save **My Default**,
which replaces the workspace default for them until they click **Use
Workspace Default**.

### Tools

The **Tools** tab sets each optional tool to **Automatic** (agents use it
without asking), **Ask first** (a person approves each use), or **Off** (no
agent in the workspace can use it).

A custom agent can choose **Auto** or **Approval** for itself, and its
choice wins over this tab. It can't use a tool that is **Off** here. Core
abilities aren't listed and can't be turned off.

### Members and invitations

To invite someone:

1. In **Workspace Settings**, click **Invitations**.
2. Click **Invite**.
3. Enter their **Email**, choose a **Role** (**Admin**, **Member**, or
   **Read Only**), and optionally change **Expires in days**.
4. Click **Create Invite**.
5. Click **Copy Link** and send it to them. The platform doesn't email
   invitations. They must sign in with the invited email address.

The **Members** tab lists everyone and their role. Owners and admins can
remove members from a team workspace.

### Do Not Email

No agent emails anyone on this list. A send that includes one sends nothing
and names them, so drop them and try again. Only owners and admins remove
addresses.

## Things the platform doesn't do

Say so plainly when someone asks for these:

- Edit or branch an earlier message, or restore a deleted conversation.
- Add a memory by hand on the **Memory** page.
- Change a member's role without removing and re-inviting them.
- Send email, such as invitations or failure alerts.
