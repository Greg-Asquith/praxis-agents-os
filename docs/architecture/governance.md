<!-- docs/architecture/governance.md -->

# Governance and lifecycle

- **Status:** Living policy document.
- **Rule:** Implementation changes cite the relevant section (for example,
  "per `governance.md` §3 Retention"). Any deliberate deviation is recorded
  back into this note in the same pull request. When a policy ships, its cell
  moves from `[default — confirm at review]` to _(enforced)_.
- This note contains **policy, not implementation**. Enforcement details
  live in the code and tests that implement it.

Every default below is marked `[default — confirm at review]` unless marked
_(enforced)_. Flipping a default updates this note alongside the code.

## 1. Role matrix

Role definitions use the `WorkspaceRole` values `owner`, `admin`, `member`,
and `read_only` in `models/workspace.py`. The role sets are `MANAGER_ROLES`
(`owner` and `admin`), `EDITOR_ROLES` (also `member`), and `READ_ROLES` (also
`read_only`) in `services/workspaces/utils.py`. Access checks use `require_role` and the
`require_owner`/`require_editor`/`require_read` shortcuts
(`core/dependencies.py`). Super-admin is an email allowlist
(`require_super_admin`, `core/dependencies.py`). A listed address signs
up through OAuth with a provider-verified email, or an existing super admin
creates it. Password registration refuses listed addresses, with or without
an invitation token, so nobody can claim an unused super-admin address
before its owner signs in.

Legend: ✓ allowed, — denied. All non-_(enforced)_ cells are
`[default — confirm at review]`.

| Operation                                                                                       | read_only | member | admin | owner |
| ----------------------------------------------------------------------------------------------- | --------- | ------ | ----- | ----- |
| View agents/schedules/skills/files/KB/artifacts                                   | ✓         | ✓      | ✓     | ✓     |
| Create/edit agents, skills _(enforced: EDITOR)_                                                 | —         | ✓      | ✓     | ✓     |
| Create schedules _(enforced: `agent_schedules/authorisation.py`)_                               | —         | ✓      | ✓     | ✓     |
| Mutate others' schedules _(enforced: owner-or-admin)_                                           | —         | —      | ✓     | ✓     |
| Upload/edit/delete files _(enforced: `services/files` access gates)_                            | —         | ✓      | ✓     | ✓     |
| Hard-delete / purge files _(enforced: `require_file_purge_access`)_                             | —         | —      | ✓     | ✓     |
| Connect/revoke own user-scoped integrations _(enforced)_                                        | —         | ✓      | ✓     | ✓     |
| Connect/revoke workspace-scoped integrations _(enforced)_                                       | —         | —      | ✓     | ✓     |
| Select integration resources / set conversation context / edit context groups _(enforced)_      | —         | ✓      | ✓     | ✓     |
| Set the workspace default active context _(enforced: owner or admin)_                           | —         | —      | ✓     | ✓     |
| Let agents select accounts _(enforced: owner or admin)_                                         | —         | —      | ✓     | ✓     |
| Set one's own default active context in a shared workspace _(enforced: own membership only)_    | ✓         | ✓      | ✓     | ✓     |
| View credential metadata — never secret values _(enforced)_                                     | —         | —      | ✓     | ✓     |
| Enter API keys / secret references _(enforced)_                                                 | —         | —      | ✓     | ✓     |
| Replace API keys / service-account keys on an existing connection _(enforced)_                  | —         | —      | ✓     | ✓     |
| Create/edit KB documents _(enforced)_                                                           | —         | ✓      | ✓     | ✓     |
| Delete workspace-scope memories _(enforced)_                                                    | —         | —      | ✓     | ✓     |
| Edit/delete own-scope (user/agent) memories _(enforced)_                                        | —         | ✓      | ✓     | ✓     |
| Create artifacts via agents _(enforced)_                                                        | —         | ✓      | ✓     | ✓     |
| Edit published platform Artifacts directly or through agents _(enforced)_                       | —         | ✓      | ✓     | ✓     |
| Create/revoke artifact share links _(enforced)_                                                 | —         | ✓      | ✓     | ✓     |
| View Brand Kits and the confirmed master kit _(enforced: any member)_                           | ✓         | ✓      | ✓     | ✓     |
| Create, edit, or delete Brand Kits _(enforced: EDITOR)_                                         | —         | ✓      | ✓     | ✓     |
| Move a Brand Kit to another workspace _(enforced: MANAGER in both workspaces)_                  | —         | —      | ✓     | ✓     |
| View audit log _(enforced: MANAGER)_                                                            | —         | —      | ✓     | ✓     |
| View and add to the Do Not Email list _(enforced: EDITOR)_                                      | —         | ✓      | ✓     | ✓     |
| Remove an address from the Do Not Email list _(enforced: MANAGER)_                              | —         | —      | ✓     | ✓     |
| Remove other workspace members _(enforced; super-admin exception below)_                        | —         | —      | ✓     | ✓     |
| View security events _(enforced: super-admin only — `security_events` has no workspace column)_ | —         | —      | —     | —     |
| Configure agent tool policies _(enforced: EDITOR via agents)_                                   | —         | ✓      | ✓     | ✓     |
| Change the built-in agent's model, availability, tool policies, and workspace instructions _(enforced: MANAGER)_ | — | — | ✓ | ✓ |
| Favorite the built-in agent _(enforced: EDITOR)_                                                | —         | ✓      | ✓     | ✓     |

Super admins can remove other members of a team workspace they belong to,
regardless of their workspace role. Personal workspaces and the last active
owner remain protected. Removal retains the account and other workspace
memberships and records audit and security events. _(enforced)_

Published platform Artifact updates use the initiating user's live editor
authority, including during delegated and resumed agent execution. The save
retains a reviewed version and immediately publishes the resulting immutable
version to every workspace. Initial platform publication, withdrawal, and
deletion remain super-admin operations. Direct super-admin management retains
its workspace-role exemption; agent execution retains its editor-role gate.
_(enforced)_

Conversation reads require chat ownership or an explicit workspace share.
All active members can read shared root chats. Only the chat owner can enable
sharing. Workspace owners and admins can revoke an existing share. Execution
ownership, approvals, credentials, and delegated transcripts retain their
existing boundaries. See the [workspace chat-sharing decision](workspace-chat-sharing.md).
_(enforced)_

Context Groups inherit the active workspace's scope. In a shared workspace,
group members must come from connections owned by that same workspace. In a
personal workspace, groups may additionally include connections owned by the
active actor, but never connections owned by another workspace. Standalone
resource context intentionally retains actor-or-workspace visibility, including
personal connections selected while acting in a shared workspace.

Each workspace can save a default active context that new conversations start
with. Owners and admins set it (`PUT /integrations/context/default`); every
active member can read it. It's a saved pre-selection, not a grant: it
resolves for the person starting the conversation, under the same visibility
rules as a manual selection. Its resources follow the Context Group rule, so a
shared workspace's default holds only workspace-owned resources. A shared
workspace default can also name a personal integration provider, such as
Gmail, which resolves to each person's own connected account; a personal
workspace default names exact accounts instead. _(enforced)_

In a shared workspace, each active member, `read_only` included, can also save
their own default (`PUT` and `DELETE /integrations/context/default/mine`). It
is stored on the caller's own membership row, validated like a manual
selection (so it can hold their own personal accounts), and replaces the
workspace default for them rather than merging with it. A member default saved
with no targets means "start with nothing"; clearing it returns the member to
the workspace default. Personal workspaces don't use it. _(enforced)_

An agent can have its own default (`agents.default_active_context`), which
replaces both. Anyone who can edit the agent can set it: members and above, or
owners and admins for the built-in agent. It follows the workspace default's
target rules, resolves for the person starting the conversation, and grants
nothing, so a member's choice can pre-select accounts for other people but
never give them access. Changes are audited with the previous and new targets.
_(enforced)_

Owners and admins can let agents select accounts
(`agent_context_selection_enabled`, off by default; the change is audited).
An agent in a conversation can then add an account or Context Group for a
provider that has nothing selected. It can add only what the person running
the conversation could select, and only for its own tools, and it can't change
or remove a selection. The audit event records `"source": "agent"` and the run
ID. Scheduled, delegated, and event runs can't select. _(enforced)_

Memory authorization uses two explicit interpretations of the matrix. A
user-scoped memory is visible and mutable only to its owning user, including
when another workspace member is an admin or owner. Workspace-scoped memory
edits are member+, matching KB document edits; archive and purge remain
admin+. Agent-scoped memories are workspace-visible and member-editable.
_(enforced)_

## 2. Approval defaults by tool effect

Mechanics are the registry `effect` metadata, the dispatch choke point, and
the policy resolution order. A tool's effective policy is the agent's
`tool_policies` entry, else the workspace default in
`workspace_tool_settings.policy`, else the definition's `default_policy`.
Owners and admins set workspace defaults and availability on the **Tools** tab
of workspace settings. A saved value the tool doesn't support falls through to
the next layer, so a stale `auto` never loosens an approval-only tool. The
agent form saves an agent policy only when it differs from the workspace
default. _(enforced)_ The following rules define the defaults:

- `effect="read"` tools default `auto`. [default — confirm at review]
- `effect="write"` tools targeting **Praxis-internal state** (todos,
  Praxis Files, memories, KB documents — Praxis owns the
  KB) are internal in the run envelope. Their tool-level approval policy
  can still be stricter: durable Praxis file writes require approval even
  though they do not cross the Praxis boundary, and agent-initiated KB
  document writes default `approval` through the KB write-policy choke
  point. _(enforced for todos, Praxis Files, and auto-mounted
  memory. There is deliberately no agent KB write tool; the recorded
  default applies when one ships.)_
- Memory saves, updates, and forgets run without approval (owner,
  2026-11-20). There is no core kind that needs approval; anything that must
  shape every conversation belongs in the agent's instructions, which a
  person edits. An agent or workspace approval policy can still require
  approval for the memory tools. _(enforced)_
- Learning from past conversations writes and tidies memories without
  approval, as the agent's own memory writes do. It never changes a person's
  memory or one a person edited, and its changes keep their history.
  It is on by default, and owners and admins can turn it off for the
  workspace. _(enforced)_
- Memories that relate to a message come up in that turn without approval
  (owner, 2026-11-20). Recall reads only the scopes visible to the run, and a
  person controls it by editing or forgetting a memory, stopping one coming
  up automatically, or turning recall off for the workspace (owners and
  admins). _(enforced)_
- Agent skill writes (`create_skill`, `update_skill`) always require approval.
  They are internal writes, but any agent that can see a saved skill may
  follow it, so the tools support only the `approval` policy. Agents can
  change only the skills their user can change in the UI. _(enforced)_
- Office document edit and create tools (`edit_presentation`,
  `edit_workbook`, `edit_word_document`, and the matching `create_*` tools)
  are internal writes that default to `auto`. They parse Files in a bounded
  worker process on Praxis servers, so no workspace File bytes reach a
  provider sandbox. An edit appends a File revision only when its base
  revision is still current. A Code Mode script that has read File text is
  tainted, so its edit and create calls wait for approval even under `auto`.
  _(enforced)_
- `effect="write"` tools with **external side effects** (integration
  writes such as Google Drive or SharePoint mutations, artifact publication,
  and external KB writes) default `approval`. _(enforced for integration
  writes and artifact publication; no external KB targets exist)_
- Tool policy and human approval never grant a workspace role. Runtime
  dispatch reloads the initiating user's active membership and requires
  `EDITOR_ROLES` before every `effect="write"` invocation; read-only members
  may continue conversations and use `effect="read"` tools. _(enforced)_
- Code mode never aggregates or weakens tool decisions. The outer
  `run_code` tool has no side effect; every nested call independently
  retains its declared effect and egress, active membership and role check,
  run-envelope verdict, approval policy, output contract, bounds, and audit
  record through the same dispatch choke point as a direct call. A nested
  approval carries the same staged-content, expiry, and audit treatment as a
  direct call's approval. Eligible gated and write tools may therefore be
  callable from `run_code` scripts; every decision remains scoped to one nested call
  and its validated effective arguments. _(enforced)_
- Batch consent is one list-shaped call whose complete bounded row set the
  operator reviews and may edit before approval. The edited set is what
  executes and what the audit digest records. No Code Mode mechanism approves
  arguments the operator has not seen. _(enforced)_
- When the approver edits an approval, the agent's next step reads which
  fields changed, by name and row count, beside the tool result. The note is
  written by the server and carries no values or text a person typed, and
  the agent is told to treat the changes as the approver's decisions. A
  nested Code Mode call's note reaches the agent on the script's result.
  _(enforced)_
- Any tool that **spends money**, such as a Google Ads mutation, is
  `approval` with `supports_auto=False` — per-agent configuration may not
  weaken it. _(enforced)_
- `generate_video` and `edit_video` are billed to the deployment's own
  Google account, like every model call (each deployment runs in the
  customer's infrastructure with their own provider accounts). A clip costs
  about $0.07 to $0.21 a second, so each tool defaults to `approval` and
  shows the model, the full prompt or instruction, and the estimated cost on
  the card. Unlike ad spend, which is approval-only, an owner can set them
  to `auto` per workspace or agent. Each call writes a `media_generations`
  record before the provider call and records the provider's ID before
  waiting, so one tool call never pays twice. A call its run left open is
  settled by a sweep once the run has finished: a clip the provider finished is
  saved and metered once, anything else is marked failed, and the run's
  recovery evidence lists the possible charge. _(enforced)_
- Omni video generation runs on Google's `global` endpoint, which may
  process data outside the EU, and keeps each interaction on Google's side
  (`store: true`) so a later edit can chain from it. Google's retention
  period for stored interactions isn't confirmed. On Vertex, Omni is offered
  only when `GOOGLE_VERTEX_LOCATION` is `auto` or `global`, so pinning a
  regional location turns it off. _(enforced)_
- The Google Search Console Indexing API tool is also `approval` with
  `supports_auto=False`. Each action consumes a shared daily quota and Google
  permits notifications only for eligible job posting and livestream video
  pages. _(enforced)_
- Every agent email send is `approval` with `supports_auto=False`
  (`gmail_send_message`, the Outlook sends, the iCloud Mail send and reply,
  and both mail merge tools), so
  no agent setting lets one send without a person's approval. _(enforced)_
- Saving or changing a draft (`outlook_mail_create_draft`,
  `icloud_mail_create_draft`, `icloud_mail_edit_draft`) is `auto` by default,
  because nothing is sent, and an operator can set it to `approval`. Sending
  a saved draft (`outlook_mail_send_draft`) is a send. _(enforced)_
- A mail merge (`gmail_send_mail_merge`, `outlook_mail_send_mail_merge`) is
  batch consent that uses shared quota: one approval sends up to 500 emails
  from the approver's own mailbox, in the background. Approval needs a test
  of the current subject, body, and fallbacks, enforced on the server
  through the review seam; any edit to them needs a new test. The test is an
  external write before approval, which is acceptable because only a
  person's click on the card can start it, never the agent; it goes only to
  the sender's own address, whatever the recipient list says; it passes the
  Do Not Email guard; and it is audited and counted against the mailbox's
  daily budget, at most 10 per approval. The approved merge sends nothing
  inside the turn; a background job sends it and never resends without
  reconciling first ([mail merge](../implementation/mail-merge.md)).
  _(enforced)_
- Non-interactive principals: scheduled runs stamp a server-minted
  side-effect grant at run preparation time; the default is
  `require_approval`, and schedules may explicitly opt into `allow` when
  they are expected to perform external writes. Unapproved external writes
  under `require_approval` pause through the normal approval flow, while
  internal writes continue automatically. Delegated and sub-agent runs
  inherit the parent's side-effect grant and delegation cap at child-run
  creation. Sub-agents also inherit the parent's tool selection and
  policies, with delegation and memory writes removed. _(enforced)_

### Root-owned approval continuations

The main run owns approval mutations for its specialist runs. Consent names
one current proposal revision and exactly one decision for every leaf action.
Repeated native tool-call IDs in different runs do not share consent.

Accepted decisions are durable before execution starts. One execution owner
claims the reservation, and a repeated submission cannot execute it again.
A different repeated submission is a conflict, not acceptance of its changes.
Approval, cancellation, and expiry coordinate under the same root-first locks.
Reserved child batches wait for the parent to claim them and do not expire
independently while the valid parent reservation remains active.

A missing or terminal specialist cannot become a replacement approval or a
new specialist invocation. Uncertain approved effects stop the family with a
blocked outcome. Recovery retains bounded completed and uncertain action
references and specialist transcript links before removing executable state.
Operators review that evidence before giving another instruction. The system
does not automatically replay accepted effects after a crash.

An external integration write records its requested intent before the first
provider request. When a multi-step write learns an external identity, such
as the video ID of an upload session, it records that ID as a checkpoint
before sending the request that depends on it, and stops if the checkpoint
can't be recorded. Any external write with no terminal record stopped
mid-way, so recovery lists it as uncertain, with the IDs it learned when it
recorded checkpoints. This holds whether or not an approval named the write:
when a run stops with such a write open, settlement builds recovery evidence
even if the run never asked for approval. Operators
reconcile from those IDs in the provider's own tools; nothing resumes or
resends the write. _(enforced: `services/integrations/operations.py`)_

### Do Not Email

Each workspace keeps one Do Not Email list
(`workspace_email_suppressions`). Every entry has a required reason, and
every addition and removal writes an audit event with the address and the
reason. Members add addresses; only owners and admins remove them, because a
removal lets agents email that person again. Read-only members can't see the
list. An entry also covers the other ways of writing the same mailbox: the
check ignores case, a plus-tag on any domain (`dana+news@` is `dana@`), and
dots in a Gmail address, and treats `googlemail.com` as `gmail.com`. Each
entry stores that form as its `match_key`, which is unique in the workspace.
It doesn't cover a whole domain. The send tools accept one plain address per
recipient, with no display name, so the string they check is the address the
provider delivers to.
_(enforced: `routes/email_suppressions/`, `utils/validation.py`)_

Every agent email send checks the list when it sends, not only at approval,
so an address added after approval is still refused. The check is one
function, `find_suppressed_recipients`
(`services/email_suppressions/check_recipients.py`), which single sends
reach through `refuse_suppressed_recipients`. It is called by
`gmail_send_message`, `outlook_mail_send_message`,
`outlook_mail_reply_to_message`, `outlook_mail_forward_message`, and
`outlook_mail_send_draft`, `icloud_mail_send_message`, and
`icloud_mail_reply_to_message` after the final recipients are known and
before the provider's send request. Outlook replies and forwards read the
draft's recipients back from Outlook first, because Outlook fills them in. An
iCloud Mail reply works its recipients out from the original's headers when
the card is shown, and sends to the ones the approver saw. A single
send with any listed recipient sends nothing, because a partial send isn't
what the operator approved. The approval card also names listed recipients
it can resolve from the arguments and blocks approval until they're
removed. The tool result names the refused address so the agent can drop
it; no tool reads the list or its reasons. _(enforced)_

## 3. Retention and deletion

Two rules govern deletion:

1. **Deletion is symmetric.** Soft-deleting a row that owns blobs marks the
   blobs for deletion. The cleanup job permanently deletes the rows and blobs
   together.
2. **Audit rows survive their subject's deletion.** Audit foreign keys are
   `ondelete="SET NULL"` _(enforced: `models/audit_event.py`)_.

Cleanup operations use the generic jobs system, with one operation per resource
registered by the owning domain). Values not marked _(enforced)_ are
`[default — confirm at review]`.

| Resource                             | Soft delete                                      | Hard delete after                                                                | Storage cascade                                   | Audit survives                                      | Export                                                                                |
| ------------------------------------ | ------------------------------------------------ | -------------------------------------------------------------------------------- | ------------------------------------------------- | --------------------------------------------------- | ------------------------------------------------------------------------------------- |
| Files/FileRevisions                  | ✓ _(enforced)_                                   | 30 d _(enforced)_                                                                | tombstone blob; sweeper deletes both _(enforced)_ | ✓ _(enforced)_                                      | single-file signed downloads _(enforced)_; batch export [default — confirm at review] |
| Jobs + payloads                      | terminal rows kept _(enforced)_                  | 30 d _(enforced)_                                                                | n/a                                               | counters only _(enforced)_                          | —                                                                                     |
| KB documents/chunks/embeddings       | ✓ _(enforced)_                                   | 30 d after soft-delete; chunks/vectors cascade on hard-delete _(enforced)_       | n/a (canonical markdown in Postgres)              | ✓ (audit rows have no subject FK) _(enforced)_      | ✓ (canonical markdown) _(enforced)_                                                   |
| Memories                             | supersession and archive by default _(enforced)_ | archive at `expires_at`; hard-delete only by an explicit user purge _(enforced)_ | n/a                                               | ✓                                                   | ✓                                                                                     |
| Credentials                          | revoke = soft _(enforced)_                       | 30 d after revoke; tokens crypto-shredded at revoke _(enforced)_                 | n/a                                               | metadata only, never values                         | —                                                                                     |
| Integration resources/discovery runs | ✓ / plain rows _(enforced)_                      | 90 d _(enforced)_                                                                | n/a                                               | counters                                            | —                                                                                     |
| Artifact shares                      | revocable _(enforced)_                           | at `expires_at` (default 7 d) _(enforced)_                                       | n/a                                               | ✓ _(enforced)_                                      | —                                                                                     |
| Audit events                         | append-only                                      | 400 d                                                                            | n/a                                               | n/a                                                 | ✓ (super-admin)                                                                       |
| Security events                      | append-only                                      | 400 d                                                                            | n/a                                               | n/a                                                 | super-admin only                                                                      |
| Conversation todos                   | follows the conversation lifecycle               | with conversation                                                                | n/a                                               | digest rows                                         | —                                                                                     |
| Conversation summaries               | derived rows, one per trim watermark             | with conversation; safe to regenerate                                            | n/a (bounded Postgres text)                       | no separate audit; source messages remain canonical | —                                                                                     |

### Deleting and deactivating users

A super admin can deactivate a user or delete one. Both end the user's
sessions and turn off every active schedule that runs as them, with an audit
event giving `user_deactivated` or `user_deleted` as the reason
_(enforced: `agent_schedules/disable_user_schedules.py`)_.

- **Deactivation is reversible.** The user's memberships stay, so
  reactivating them restores their workspace access. Their schedules stay off
  until they turn them back on.
- **Deletion ends memberships.** It also soft-deletes the user's sign-in
  records and revokes their personal connections in the same transaction:
  each credential is crypto-shredded, its connection marked revoked, and any
  secret stored under the user's namespace removed
  _(enforced: `users/delete_user.py`)_.

Membership checks for background work also require the user to be active and
not deleted: schedule run preparation, runtime actor loading, and the role
check before each tool call. A run that was already queued is refused even if
the membership row is still present. Inactive owners don't count toward the
last-owner rule.

## 4. Quotas and cost controls

All limits initially use **counters and admin visibility without hard
enforcement**. Values not marked _(enforced)_ are
`[default — confirm at review]`.

| Quota                   | Default                                                                                                                                                                                                                                               |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Per-workspace storage   | 10 GB _(counter + soft flag enforced; no hard enforcement)_                                                                                                                                                                                           |
| Upload size             | existing `core/settings/files.py` keys: `MAX_FILE_SIZE_DOCUMENT` (100 MB), `MAX_FILE_SIZE_AGENT_FILE` (100 MB), `MAX_FILE_SIZE_AVATAR` (5 MB), `MAX_FILE_SIZE_ICON` (2 MB), `MAX_FILE_SIZE_IMAGE` (10 MB), `MAX_FILE_SIZE_VIDEO` (100 MB), `MAX_FILE_SIZE_SOURCE_VIDEO` (4 GiB, workspace uploads on GCS and S3, and renderer outputs copied into Files on any provider) _(enforced)_ |
| Embedding budget        | 2 M tokens/month/workspace _(enforced)_                                                                                                                                                                                                               |
| Job concurrency         | 4/workspace, observed at claim time; global cap = worker batch/concurrency settings _(counter and claim-seam enforcement in place)_                                                                                                                   |
| Per-run token/step caps | runtime `UsageLimits` + `max_steps`; unattended schedules may tighten request and total-token limits through schedule completion contracts; progress reviews can extend `max_steps` up to a hard cap _(enforced)_ |
| Artifact-share creation | 10/hour/workspace _(enforced)_                                                                                                                                                                                                                        |
| Integration API retries | `Retry-After`-aware, bounded attempts _(enforced)_                                                                                                                                                                                                    |

Delegation uses a shared cumulative usage counter and the intersection of parent,
child, and saved run ceilings. Approval continuations can tighten saved ceilings
but cannot widen them. The one exception is a progress review at the agent's
`max_steps` limit: a reviewer model can grant another `max_steps` of model
requests, up to `AGENT_RUN_PROGRESS_REVIEW_MAX_GRANTS` times per run, and each
grant is saved and audited on the root run. Each agent has a setting that
turns reviews off, so its step limit always pauses for a person. Schedule,
token, tool-call, and time limits stay hard, and any reviewer failure pauses
the run for a person. A parent budget failure ends the root with
`budget_exhausted`; a stricter specialist-only ceiling can stop that specialist.
Request limits count model requests, so an already-approved action from the last
permitted request can settle. Token limits use observed usage and can overshoot
during a streamed response; they are not monetary guarantees. _(enforced)_

## 5. Secrets operating model

- Production **requires** a cloud secret-manager provider (GCP Secret
  Manager, Azure Key Vault, or AWS Secrets Manager, behind a provider
  contract like storage). Dev uses an env-var/encrypted-file provider,
  **local-only** the way console email is; the production-safety
  `model_validator` in `core/settings/__init__.py` rejects a missing
  or incompletely configured secret provider outside local environments.
  _(enforced)_
- The API accepts **references only** (`{provider, name, version}`). A raw
  secret value in a request body is a validation error — except the
  deliberate api-key connect flow, which immediately writes the value
  to the manager and stores only the reference. _(enforced)_
- Only OAuth tokens are stored (encrypted) in Postgres; everything else is
  a reference resolved at call time. _(enforced)_
- Rotation adds a secret version and starts asynchronous connection discovery. The old
  version stays readable while the new version is checked. Reference
  credentials are replaced in place on the existing connection, without
  changing auth mode or deleting externally owned secrets. _(enforced)_
- The local-only encrypted store has its own API-root-anchored path, separate
  from served object storage. API and worker processes coordinate through an
  OS-level lock, and same-directory atomic replacement prevents partial or
  lost writes. Secret-store availability failures are operational 503s; they
  preserve credentials and prior resources for discovery retry rather than
  requesting reauthentication. _(enforced)_
- Entry rights follow section 1 and require an admin or owner. [default — confirm at review]
- Audited events: reference create/update/delete and every **resolve
  failure** — never secret values, and no audit on successful resolves (too
  noisy). _(enforced)_

## 6. Notification policy

In-app delivery uses the notification service package
`services/notifications/`. Each person reads their own notifications from the
bell in the app header, which lists rows for the active workspace and rows
with no workspace, such as a personal connection's. The routes under
`/notifications` return and change only the signed-in person's rows; the
recipient check in `services/notifications/utils.py` stands on top of row-level
security, which lets every workspace member see the workspace's rows. Email
delivery is pending. Workspace invitations
create neither email nor in-app notifications, so the inviting operator shares the returned link.
A pending, unexpired invitation may admit account creation while signup is
closed; OAuth requires the provider-verified address and auto-accepts on full
sign-in, while password registration requires the raw invitation token. Rows not marked
_(enforced)_ are `[default — confirm at review]`.

| Event                                                     | Notify (in-app) | Recipient                                       |
| --------------------------------------------------------- | --------------- | ----------------------------------------------- |
| Schedule run terminal failure / auto-disable              | ✓               | schedule owner                                  |
| OAuth integration `needs_reauth`                          | ✓ _(enforced)_  | connecting user _(enforced)_                    |
| Reference integration `needs_credential`                  | ✓ _(enforced)_  | connecting user                                 |
| Integration discovery terminal failure                    | ✓ _(enforced)_  | connecting user _(enforced)_                    |
| Job pipeline failure — only after final retry exhausted   | ✓ _(enforced)_  | initiator (`initiated_by_user_id`) _(enforced)_ |
| Every tool invocation, successful runs, routine refreshes | — (audit only)  | —                                               |


## Approval rollback boundary

A backend that predates saved owner, approval-batch, reservation, or
effective-budget metadata is not a compatible rollback target. Stop admission
and execution before a reviewed metadata-compatible repair. Keep saved
approvals and effect evidence intact.
