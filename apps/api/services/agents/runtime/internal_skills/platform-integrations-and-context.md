---
name: platform-integrations-and-context
human_name: Integrations & Context Guide
description: Use when someone asks how to connect or remove an account, such as Google Ads, make a context group, or add a widget to Home, where to keep information, or how to add, change, or remove a skill, Knowledge Base document, file, artifact, or memory. Gives exact screen names and steps.
---

# Integrations and context guide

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
  - Agents, conversations, active context, approvals, or schedules:
    `internal-platform-agents-and-schedules`.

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

A widget is a small view for **Home**, such as weekly sessions. Ask an agent
for one, then click **Add To Home** on its card. To add one the workspace
already has, go to **Home**, click **New Widget**, and open it under **From
This Workspace**.

Owners and admins can open the menu beside **New Widget** and click **Set As
Everyone's Default**. People who haven't changed their own Home then see those
widgets. Anyone with their own can click **Reset To Workspace Default**.

For any artifact but a widget, owners and admins can click **Create Share
Link** to share the current version outside the workspace. Choose an expiry (1, 7, or 30 days), and click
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

## What memory doesn't do

Nobody can add a memory by hand on the **Memory** page. Say so plainly when
someone asks.
