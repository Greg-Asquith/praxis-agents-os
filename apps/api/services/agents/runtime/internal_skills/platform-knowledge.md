---
name: platform-knowledge
human_name: Platform Guide
description: Use when someone asks where to find a screen, what each role can do, or how to change something for the whole workspace, such as its name, default model, default context, members, and invitations, turning a tool on or off for every agent, or the Do Not Email list. Also covers what the platform doesn't do. Gives exact screen names and steps.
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
- One guide answers most questions. Call `load_capability` for another only
  when part of the question is about something this one leaves out:
  - Agents, conversations, active context, approvals, or schedules:
    `internal-platform-agents-and-schedules`.
  - Connected accounts, context groups, skills, the Knowledge Base, files,
    artifacts, widgets, or memory: `internal-platform-integrations-and-context`.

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
