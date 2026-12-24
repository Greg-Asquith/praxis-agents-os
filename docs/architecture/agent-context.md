<!-- docs/architecture/agent-context.md -->

# Agent context systems

Praxis has four operator-facing context systems: Skills, Files, the Knowledge
Base, and Memories. This document explains how each system adds information to
an agent's context and where future features belong. It also distinguishes
internal conversation-summary compaction from memory.

All prompt-side injection flows through the single system-prompt assembly
point in `apps/api/services/agents/runtime/prompt.py`; all tool-side access
flows through the runtime tool registry. New context sources must extend
those two seams rather than adding a third path.

For an operator-focused comparison, see [Choose between skills, files, the
Knowledge Base, and memories](../guides/skills-files-knowledge-memories.md).

## At a glance

| Comparison         | Skills                                                                  | Files                                                                                      | Knowledge Base                                                            | Memories                                                                                            |
| ------------------ | ----------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| Answers            | "How do I do this task?"                                                | "Work with this specific document"                                                         | "What does the workspace know?"                                           | "What has the agent learned over time?"                                                             |
| Content            | Procedural instructions + reference docs                                | Arbitrary documents with revision history                                                  | Canonical markdown, chunked and embedded                                  | Durable facts with provenance                                                                       |
| Storage            | `skills` table; docs in object storage                                  | `files` / `file_revisions` / `file_references` / `file_uploads`; content in object storage | `kb_documents` / `kb_chunks` (markdown in Postgres, `HALFVEC` embeddings) | `agent_memories` (markdown in Postgres, `HALFVEC` embeddings)                                       |
| Enters context via | `skills` prompt block + auto-mounted `search_skills` / `load_skill`      | `available_files` prompt block + auto-mounted file tools + turn attachments                | `knowledge` instruction prompt block + auto-mounted search tools          | Relevant memories recalled with each turn's message + auto-mounted memory tools                     |
| Retrieval          | Lexical match on name and description                                   | None                                                                                       | Hybrid RRF: lexical + pgvector semantic + recency                         | Hybrid RRF with read-time confidence decay (shares `services/retrieval/`)                           |
| Scope              | Workspace rows plus platform rows shared with every workspace           | Workspace and published platform; conversation visibility via `file_references`                                   | Workspace and published platform, with per-user private tier                                | Per workspace/agent/user scope                                                                      |
| Agent-writable     | Yes (`create_skill` / `update_skill`; workspace skills, always approval) | Yes (`write_file`; auto by default, approval configurable)                                 | No (read tools only)                                                      | Yes (`save_memory` / `update_memory` / `forget_memory`; auto, under the agent and workspace approval policies) |
| Status             | Shipped end to end                                                      | Shipped end to end                                                                         | Shipped end to end                                                        | Shipped end to end                                                                                  |

## Built-in agent identity

Every workspace has one built-in agent (`agents.is_builtin`). Its `identity`
prompt block renders the code-owned base instructions from
`services/agents/builtin/identity.py`, followed by the row's `instructions`
under a "Workspace instructions" heading when owners or admins have set any.
The block has no prompt budget: the API caps instructions at 20,000
characters, and the base never reduces that allowance.
`AgentRead.base_instructions` exposes the base text read-only, so the form
shows what actually runs. Release changes to the base apply with no data
migration.

The name is derived from the workspace ("Acme Agent") or, in a personal
workspace, the owner's first name ("Alex's Agent", else "My Agent"). The row
stores no name. `Agent.name` is a hybrid property: in SQL it computes the
built-in name on every read, and on an instance it returns the loaded derived
name or the stored `custom_name`. Lists, joins, audit labels, and runtime
prompts therefore follow renames with no sync step. A check constraint keeps
the stored name null for the built-in agent only. Workspace creation
and personal-workspace provisioning create the agent; migration `core_0063`
created it for workspaces that existed before.

## Sub-agent identity

A sub-agent's `identity` block is the instructions its parent wrote in the
`run_subagent` call, and a `subagent` block tells it that nobody can answer
questions and that its final message is all the parent receives. It keeps the
parent's memory search, and drops the memory-saving guidance because it has
no memory-write tools. See
[agent runtime](agent-runtime.md#sub-agents).

## Skills

Reusable _procedural_ knowledge: how an agent should perform a class of task.

- **Model.** `apps/api/models/skills.py`. A skill is `name`, `human_name`,
  `description`, full `instructions`, and a `documentation_refs` manifest for
  attached reference documents (original + converted markdown in object
  storage under `workspaces/{workspace_id}/skills/{skill_id}/`). Workspace
  skills have a workspace owner. Text-only platform skills have no workspace
  owner and are available to every workspace.
- **Runtime.** Agents aren't assigned skills. Every agent can use each
  active skill its workspace can see: the workspace's own skills plus
  platform skills. A short `skills` prompt block tells the model to search
  before a task. Auto-mounted tools (`services/agents/runtime/tools/skills.py`)
  provide three-level progressive disclosure: `search_skills` matches query
  words against name, display name, and description (no query lists every
  skill, capped at 50); `load_skill` returns the full `instructions` and the
  list of ready documents; `read_skill_document` serves one document and
  refuses until this conversation has loaded the skill. A workspace skill
  shadows a platform skill with the same name. Inactive skills are hidden.
  The system prompt never lists skills, so skill edits don't change it.
- **Internal skills.** Markdown files with `name`, `human_name`, and
  `description` frontmatter under `services/agents/runtime/internal_skills/`
  ship with the code and mount on every agent as deferred capabilities with
  the `internal-` id prefix. They have no rows, so workspaces can't edit or
  delete them, and each release updates them. `skill-authoring` teaches agents
  to interview the user, draft a skill, and save it. Three guides describe the
  product from the user's point of view, and each says when to load the others: `platform-knowledge` covers screens, roles, and workspace
  settings, `platform-agents-and-schedules` covers agents, conversations,
  approvals, and schedules, and `platform-integrations-and-context` covers
  connected accounts, skills, the Knowledge Base, files, artifacts, and memory.
  `office-documents` holds the working rules for reading, editing, and
  creating Office files and for totalling saved rows. `forecasting` covers
  gathering history for `forecast_series`, holidays and planned events, when
  not to forecast, and explaining the range and backtest.
  `video-creation-and-editing` covers the reels workflow: agreeing the brief,
  finding moments before cutting, finishing, checking clips, and reporting.
  `image-creation-and-editing` covers choosing an image tool and model,
  writing the prompt, checking results, cost, and reporting.
  `home-widgets` covers what each widget size should hold and the names of the
  design kit.
- **Agent authoring.** Agents find and read skills with `search_skills` and
  `load_skill`. Auto-mounted `create_skill` creates a workspace skill,
  or a platform skill when the user ticks the required share option on the
  approval card, and `update_skill` changes any skill the run's user may change, both through
  the same services and permission checks as the UI, with that user as actor.
  Both are approval-only, because a saved skill becomes instructions that
  every agent in its audience can load. The tools never attach documents.
- **Management.** `/skills` routes, `services/skills/`, web UI at `/skills`.
  Workspace editors manage workspace skills and can share a skill with every
  workspace by creating it with platform scope. Only its creator, while still a
  workspace editor, or a configured super admin can update or delete a
  platform skill; other users see it read-only. Sharing is the only consent
  step: a platform skill is available to every workspace's agents as soon as
  it is saved.
- **Lifecycle notes.** `load_skill` and `load_capability` call/return pairs
  are preserved across history trimming, so loaded skills survive compaction.
  `load_skill` stamps `last_used_at` on workspace skills. Platform loads stay
  read-only in the tenant transaction.

Use a skill for instructions that agents must follow for a kind of task,
including procedures and required formats.

## Files

General-purpose document storage with revision history, and the mechanism for
handing an agent a specific document to work on.

- **Model.** `apps/api/models/files.py`: `files` (logical file),
  `file_revisions` (append-only, immutable), `file_references` (non-copying
  attachment to a conversation, artifact, agent, or schedule run), and
  `file_uploads` (signed two-phase upload staging). Workspace-scoped
  `file_folders` provide optional, single-level organisation through
  `files.folder_id`; folders are not an authorization boundary. Non-markdown
  formats get background markdown extraction (job `files.extract`).
- **Runtime.** Three paths in:
  1. The `available_files` prompt block lists files referenced by the current
     conversation (capped and budgeted; see `core/settings/files.py`).
  2. Auto-mounted tools on every agent: `list_files`, `read_file` (returns
     images as native multimodal parts), and `write_file` (durable files;
     auto by default, approval configurable). File listing can be scoped by
     folder name and new writes can resolve or create an explicitly named
     folder. Office document create tools save new Files in one lazily
     created folder per conversation unless the agent names a folder.
     Generated Files retain a conversation reference so they appear in
     `available_files`. Artifact
     drafting and versioning use `create_artifact`/`update_artifact`.
  3. Turn attachments: images and PDF files enter the user prompt as
     provider-native bytes. Every other accepted document enters as bounded
     `text/plain`, using stored Markdown when present and AnyDoc conversion of
     the current revision on demand otherwise. A provenance header names the
     file, its file ID, and its original format. The conversation file
     reference keeps the original available through `read_file` and the
     Office document tools
     (`services/files/resolve_chat_attachments.py` and
     `services/files/build_attachment_user_content.py`).
- **Management.** `/files` routes, `services/files/`, web UI at `/files` with
  root folder cards, folder-scoped search and upload, single/bulk move,
  delete-with-contents, revisions, diffs, previews, and restore. Deleting a
  folder uses the normal per-file soft-delete and audit lifecycle before the
  existing sweeper purges both files and old folder tombstones.
- **Scope note.** Attachment scopes what is _listed in the prompt_, but the
  file tools can reach workspace and published platform Files. Attachment
  determines prompt listing; it does not grant access. Platform references pin
  the selected published revision. Withdrawal blocks further reads. Agent writes
  remain local to the active workspace.
- **Relationship to Artifacts.** Separate aggregates, deliberately. Files are
  the workspace's document store — inputs and working material, inert bytes
  behind signed downloads. Artifacts are agent-authored deliverables that get
  _rendered_: the CSP-locked serving pipeline, sandboxed previews, and share
  links exist only for artifacts. `create_artifact` and `update_artifact` are
  auto-mounted on every agent and remain external-effect tools with an
  approval default, while `write_file` is an internal write. The razor:
  use an artifact for content that someone views, presents, or shares. Use a
  file for data or documents kept for reference and later work. An `.html`
  file is never served as
  a page; an `html` artifact is. Published platform Artifacts are available
  through the same list and read tools, with untrusted-content framing and
  scope labels. Agent-requested edits use the initiating user's live edit
  authority and reviewed version. A save immediately publishes the immutable
  version to every workspace. Initial agent output remains workspace-owned.

Use a file when the task reads, edits, or creates a specific document. Use the
Knowledge Base when the agent must find information by searching.

## Knowledge Base

The workspace's searchable reference layer: canonical markdown that every
agent consults via retrieval.

- **Model.** `apps/api/models/kb.py`: `kb_documents` (canonical `content_md`
  in Postgres, `source_type ∈ {upload, url, manual, conversation,
  integration}`, `is_private`, optional pin to a `file_revision_id`, and an
  optional provider-neutral `integration_resource_id` source binding) and
  `kb_chunks` (chunk text, LLM-generated `context_line`, `HALFVEC(1024)`
  embedding with HNSW index, generated `tsv`). URL and integration documents
  are refreshable sources and share `source_sync_status` and
  `source_synced_at`. Integration documents additionally retain their provider
  object identity in `external_id` and `external_url`.
- **Ingestion.** `services/kb/create_document.py` → `ingest_kb_document` job:
  load markdown → hash + duplicate lock → write policy (secret scanning,
  backend-minted provenance) → chunk → annotate → `embed_kb_chunks` job.
- **Integration sources.** Providers contribute bounded source parsing,
  paged search, optional paged browse, preview, and canonical Markdown fetch
  operations through `IntegrationKnowledgeSourceDefinition`. Fetch can report
  that content is unchanged against a stored content tag, so a refresh keeps
  existing chunks without a download. Import proves that the resource and
  personal connection belong to the actor, creates a private document by
  default, and queues the ordinary workspace-owned `kb.ingest_document` job.
  Refresh resolves the creator's personal grant on a dedicated runtime session
  with workspace and user tenant context. The job session remains
  workspace-only, and provider I/O completes before ingestion takes a content
  lock. A container import, such as a whole folder, is one background job that
  pages the provider's `browse` under the same actor context and creates one
  such document per source. It re-checks the actor's access before each page
  and skips sources that already have a document. A person can keep a
  container in sync: the source scan then queues the same job on the refresh
  interval, so new sources become documents without another request. A
  synced container only adds documents, belongs to the person who created it,
  and leaves out a source whose document was deleted.
- **Refreshable sources.** URL and integration documents enter the same sync
  lifecycle and expose the same manual **Refresh** action. The ownerless,
  bounded `kb.reconcile_sources` job scans both types on one interval and
  enqueues the ordinary ingestion job, so manual and periodic refreshes
  coalesce. URL refreshes use the guarded public-address fetch path and send
  stored `ETag` and `Last-Modified` validators only on the first hop. A
  `304 Not Modified` response preserves the existing content and chunks.
- **Access loss.** A definitive URL response (`401`, `403`, `404`, or `410`),
  provider denial, missing source, unusable binding, departed creator, or
  disconnected personal grant sets the source to `unavailable` or
  `disconnected`. The same transaction clears canonical Markdown, summaries,
  hashes, and chunks, so document reads return no cached content. Transient
  errors retain the last successful content for a later retry. Search excludes
  every refreshable source whose `source_sync_status` is not `ready`.
- **Search.** `services/kb/search_chunks.py`: hybrid RRF over lexical
  (`websearch_to_tsquery`), semantic (pgvector cosine), and recency ranks,
  with lexical-only fallback when embeddings are unavailable. Settings in
  `core/settings/kb.py`.
- **Runtime.** A standing `knowledge` prompt block instructs agents to search
  the KB before answering, plus two auto-mounted read-only tools:
  `search_knowledge` and `read_document`
  (`services/agents/runtime/tools/kb.py`). Results are wrapped in the shared
  untrusted-content framing. There is deliberately no agent write tool yet.
- **Scope.** Every agent searches the active workspace and published platform
  Knowledge through one bounded ranking. Private documents (`is_private`) remain
  creator-only in their workspace. Results and citations identify ownership.
  Platform snippets use untrusted-content framing and do not override local
  facts by title. Withdrawal removes entries from subsequent reads and pickers.
- **Platform authoring.** Super admins create manual entries and entries
  pinned to platform File revisions through explicit management routes.
  Processing uses platform-owned usage and requires review before publication.
  Editing or reprocessing requires withdrawal. The Knowledge web interface for
  platform authoring and local copies remains pending. See the
  [platform ingestion contract](../implementation/knowledge-sources.md#platform-authoring-and-ingestion).
- **Relationship to Files.** Separate tables and UIs. Uploading a document to
  the KB through the web UI first creates a workspace File, then pins the KB
  document to that file revision; URL and manual KB documents have no File
  at all. A File is not searchable unless a KB document is created from it.
- **Retrieval boundary.** Integration providers supply canonical source
  content to the existing ingestion pipeline. They do not add provider-specific
  prompt blocks, agent tools, indexes, or retrieval paths. Agents reach
  imported content only through `search_knowledge` and `read_document` under
  the ordinary Knowledge Base privacy and untrusted-content rules.

Use the Knowledge Base for reference information that any agent might need to
find. Use a file when the agent must process a specific document.

## Memories

Durable, cross-conversation facts associated with a user, agent, or workspace.

- **Model.** `apps/api/models/agent_memories.py`: scoped `agent_memories` rows
  (`scope ∈ {agent, user, workspace}`) with
  backend-minted provenance (source conversation/run, creator), reinforcement
  counters, expiry, and supersession links. Content is markdown in Postgres
  with `HALFVEC` embeddings, up to `MEMORY_MAX_CHARS` characters. Every
  memory is the same kind: none is shown in every conversation, and anything
  that must shape every conversation belongs in the agent's instructions.
- **Runtime.** The backend deduplicates and reinforces matching facts and
  applies confidence decay and supersession at read time. Search is hybrid RRF
  (lexical + semantic + recency) through the shared `services/retrieval/`
  seam.
- **Recall.** Each turn with a message (a person's turn, a scheduled run's
  prompt, or a delegated task) searches the memories visible to the run with
  that message, in `execute_run` before the turn is stored
  (`services/memories/recall_memories.py`). It keeps up to
  `MEMORY_RECALL_MAX_MEMORIES` memories that match lexically or reach
  `MEMORY_RECALL_MIN_SIMILARITY` cosine similarity, within
  `MEMORY_RECALL_CHAR_BUDGET`, and adds them after the message as a
  **Relevant Memories** text part. The part's metadata
  (`recalled_memory_ids`) lists the memories shown, so later turns in the
  conversation skip them and a replayed turn sends the same request. The
  block sits in the turn, not the system prompt, so recall never changes the
  cached prefix; the system prompt has a fixed `memory` block saying memories
  can follow a message. Each line says who saved the memory and when it last
  changed. Memories learned from past conversations are in an untrusted frame;
  memories a person or an agent saved stay plain. Recall skips a memory with
  `recall_disabled_at` set and every memory when the workspace's
  `memory_recall_enabled` is false. It checks that a recallable memory exists
  before embedding the message, and a failure leaves the turn without
  memories. The conversation view, the shared view, and the transcript that
  learning reads all leave the part out. A turn without a message (an
  approval continuation) recalls nothing; the turn that started the run
  already did. The similarity floor was measured for `text-embedding-3-small`
  and needs measuring again for another embedding model.
- **Tools.** Auto-mounted `save_memory`, `search_memory`, `update_memory`, and
  `forget_memory` go through the audited tool registry and run without
  approval unless the agent or workspace approval policy asks for it.
- **Management.** `/memories` routes, `services/memories/`, and the
  **Memory** page (`apps/web/src/features/memories/`), where people review,
  correct, forget (archive), and purge memories. The page has two tabs,
  **Shared** (workspace and agent scopes, which every member can see) and
  **Private** (the viewer's user scope), from the list's `audience` filter
  and `audience_counts`; a **Used By** column says whether every agent or
  only one uses a shared memory. It also has a search (`q`, a literal match on title and content), and
  a `source` filter: `person` is a row a person wrote or edited
  (`created_by = 'user'` or `last_edited_by_user_at` set), which outranks
  `learned` (`source = 'dream'`) and `agent` (everything else). Each row
  returns `source_conversation_id` and `source_conversation_title` only when
  the viewer could open that conversation (their own, or shared in an active
  team workspace), so a memory never names another person's private chat.
  The detail's history walks every predecessor, so a merge lists each memory
  it replaced. Every human edit
  sets `last_edited_by_user_at`, including an in-place title, importance, or
  expiry change, so automatic upkeep can tell a person's memory from the row.
  An edit with `recall_disabled: true` sets `recall_disabled_at`, so the
  memory stays searchable but never comes up by itself; a content edit keeps
  it. Owners and admins turn recall off for the workspace with
  `memory_recall_enabled` on `PATCH /workspaces/{id}`; the Memory page has
  both controls (**Bring Up Automatically** per memory, and **Use Memories
  Automatically** in its Settings popover for owners and admins).
- **Learning from past conversations.** Internally called dreaming; the
  product never uses that word. It's always on for a deployment, and owners
  and admins turn it off for a workspace with `memory_learning_enabled` on
  `PATCH /workspaces/{id}`
  (**Learn From Past Conversations** in the Memory page's Settings popover
  and in Workspace Settings). Once per `MEMORY_DREAM_INTERVAL_SECONDS` the
  worker starts one run for each learning workspace with a direct
  conversation that finished a run since the last completed dream
  (`memory_dream_runs`, whose newest `window_end` is the watermark). A run
  already under way when the switch goes off fails at its next step
  (`error_code='disabled'`) and makes no more model calls. Turning it back
  on resumes from the watermark, so the next dream may read conversations
  that finished while it was off. The run reads up to
  `MEMORY_DREAM_MAX_CONVERSATIONS` conversations, oldest first, and leaves
  the rest for the next run. Each conversation is read from where the last
  dream stopped, as labelled plain text in the untrusted frame, with tool
  results clipped and credential-shaped values redacted
  (`services/conversation_review/`). A small helper model
  (`MEMORY_DREAM_MODEL`) first lists what each conversation showed is worth
  remembering, then, once per scope, chooses typed operations (`create`,
  `revise`, `merge`, `retire`, `reinforce`) over those candidates and the
  nearest existing memories. Operations name memories only by references the
  server supplied.
  - **Scope.** A workspace-visible conversation in a team workspace writes
    workspace scope; a private conversation, or any conversation in a
    personal workspace, writes user scope for its owner. The server sets the
    scope and refuses a response that puts private-chat content into
    workspace scope.
  - **Guards.** The server writes memories with `source='dream'` and
    `created_by='system'`. It never changes a person's memory or one a person
    edited (setting a memory not to come up automatically is an edit), and never recreates a memory archived as
    `forgotten` or `user_deleted`. A merge supersedes every source row to one
    new memory; a retired memory is archived as `consolidated`. Without an
    embedding it writes nothing, since neither check can run.
  - **Transport.** When Pydantic AI can batch the dream model (OpenAI,
    Anthropic, and Gemini on their direct APIs), each step sends its requests
    as one provider batch at half the standard price, and later jobs collect
    the results. Vertex and Azure offer batch processing that Pydantic AI
    doesn't drive yet, so they, and other transports, call the model directly
    inside the job.
  - **Failure.** A failed model call or batch request changes nothing for that
    conversation or scope, and that conversation is read again by a later
    dream. When every direct call in a step fails, the job retries; when
    every request in a batch fails, the run fails. A batch still open after
    25 hours is cancelled and its run fails. A run whose job fails for good is
    marked failed, so the next dream reads the same window.

Use memory for information learned during a conversation that must shape later
conversations. Store reference documents in the Knowledge Base and working
documents in Files.

## Conversation summaries (compaction—not memory)

When a conversation's history is trimmed (`services/agents/runtime/history.py`),
a background job summarizes the trimmed span with a small model and the
summary is injected as a synthetic user message at the trim watermark
(`conversation_summaries` table and `services/conversation_summaries/`).
This is per-conversation, derived, and has no user surface. It keeps long
conversations coherent; it does not persist anything across conversations and
should never be described as memory.

## Choose a home for context

- For instructions about how to do a kind of task, use a **Skill**.
- For a durable uploaded or generated document to read or edit, use a **File**.
- For a versioned agent-authored report, page, diagram, or table that someone
  views, presents, or shares, use an **Artifact**.
- For shared reference material found through search, use a **Knowledge Base
  document**.
- For learned information that must persist across conversations, use a
  **Memory**.
- For a client's colours, fonts, logos, and voice that creative work must
  follow, use a **Brand Kit**. The conversation's confirmed kit reaches the
  agent through the budgeted `brand` prompt block after `active_context`, and
  in full through `get_brand_kit`. See [Brand Kits](../implementation/brand-kits.md).
