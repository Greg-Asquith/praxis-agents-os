# Knowledge Base integration sources

Read this before changing integration imports, source refresh, or access-loss
cleanup. See [agent context architecture](../architecture/agent-context.md)
for the broader context model. Backend paths are relative to `apps/api/`.

## Platform authoring and ingestion

Super admins manage deployment-owned Knowledge through the explicit platform
management API. Manual entries and uploads pinned to a platform File revision
start unpublished. Platform sources cannot use workspace Files, private
entries, conversations, URLs, or integration credentials. The server supplies
provenance and applies the shared content limits, secret checks, and chunking.
Exact-content deduplication includes ownership scope and never compares a
platform entry with tenant-private content.

All routes require an authenticated active workspace membership and configured
super-admin authority. A super admin with read-only workspace membership can
manage platform entries. The routes are:

| Method | Path | Result |
| --- | --- | --- |
| `POST` | `/kb/platform/documents/` | Unpublished manual entry |
| `POST` | `/kb/platform/documents/from-file` | Unpublished entry pinned by `file_id` and `file_revision_id` |
| `GET` | `/kb/platform/documents/` | Bounded management list, including drafts |
| `GET` | `/kb/platform/documents/{document_id}` | Authenticated content and processing state |
| `PATCH` | `/kb/platform/documents/{document_id}` | Withdrawn entry updated and queued for processing |
| `POST` | `/kb/platform/documents/{document_id}/reprocess` | Fresh ingestion of a withdrawn entry |
| `POST` | `/kb/platform/documents/{document_id}/publish` | Reviewed entry published after an ingestion-version check |
| `POST` | `/kb/platform/documents/{document_id}/withdraw` | Publication withdrawn and earlier work invalidated |
| `DELETE` | `/kb/platform/documents/{document_id}` | Unpublished tombstone |

Publication supplies `expected_ingestion_version` from the reviewed response's
`meta.ingestion_version`. It requires a completed ingestion attempt, canonical
content matching its hash, and the complete stored chunk count. Lifecycle
mutations and their strict global audit events commit together. Tenant audit
queries cannot read these events.

Before editing or reprocessing a published entry, withdraw it. Processing and
failure keep it withdrawn. Successful ingestion prepares canonical content and
chunks for review; only an explicit super-admin publication makes it visible
under the platform database policy. Published entries join workspace retrieval
through the existing API, agent tools, and Knowledge web interface.

Platform ingestion and embedding use separate actor-owned jobs. Each job
requires an active super admin and carries the expected ingestion version.
Provider work runs outside the document write transaction. Before saving its
result, the job locks and rechecks the document's version, deletion, and
publication state. Edits, withdrawal, and deletion invalidate earlier work.
Retries replace chunks atomically and fill only missing embeddings. Annotation
uses the existing bounded untrusted-content helper without agent tools.
Embedding writes recheck collection metadata under a short transaction lock
so concurrent jobs cannot save vectors from incompatible models.
If the initiating admin loses access during processing, another super admin can
withdraw the entry to cancel that attempt, then reprocess it under their own
authority.

Platform annotation and indexing use the platform admission budget and durable
usage ledger. Query embeddings remain workspace costs. Missing embeddings keep
the existing lexical fallback contract; they do not indicate successful semantic
indexing. `meta.embedding_status` distinguishes `pending`, `ready`, and `error`,
with a bounded `meta.embedding_error` when indexing fails. Publication stops
remaining embedding work for that entry. To retry after publication, withdraw
and reprocess it. See [AI usage accounting](ai-usage.md) for admission and
failure semantics.

A live platform document retains its pinned File revision, including while the
document is a draft or withdrawn. File retention skips pinned parents. Creating
an upload entry locks the live File until the document transaction commits.

## Platform Knowledge web interface

The Knowledge Base follows Files with **All**, the workspace name, and
**Shared** tabs. **Add Document** stays in the page header across these views.
The server filters documents before counting and pagination.
Search includes workspace and published platform knowledge together. Platform
badges distinguish shared entries in lists, details, and search results. Source
and privacy use consistent neutral badges in both table layouts. Ready platform
entries show their publication state, and successful source sync does not repeat
the ready status. Refresh failures remain visible.

Super admins use **Shared** to add a manual entry or upload a document. They
can manage drafts even with read-only workspace membership. URL and integration
imports remain workspace-only. Uploads retain an unpublished platform File and
pin its confirmed revision. For documents that need conversion, keep the upload
dialog open while the upload automatically waits for processing and creates
the Knowledge draft. No second submission is needed. Failed Knowledge
creation retains that File for retry; choosing another document resets the
upload. Processing errors and changed revisions block import.

After ingestion, open the draft, review the content, and select **Publish**.
The confirmation names the audience and retains the reviewed ingestion version
if a background refresh updates the entry. Published entries require **Withdraw**
before editing or reprocessing. Withdrawal can also cancel a pending attempt
so another admin can reprocess it. Publication and lifecycle failures remain
visible for retry. Platform and ordinary reads use separate workspace-and-user
cache keys, and platform mutations invalidate cached Knowledge across workspaces.

Ordinary members can read published platform entries. Workspace editors can
select **Make a workspace copy**, which creates an independent manual entry
from the readable canonical content. **Private** is selected by default; clearing
it explains that everyone in the active workspace can read the copy. The copy
opens as a workspace document and receives no subsequent platform updates.
Read-only members have no copy or workspace editing actions.

## Published Knowledge reads

Search combines workspace documents and published platform documents in one
ranking. Both lexical and semantic candidate queries apply ownership, privacy,
source access, source-type filters, and document-ID filters before their limits.
The final result limit and optional reranker apply to that shared candidate set.
`private_only` returns only private documents created by the requesting user in
the active workspace. Query embeddings are charged once to that workspace.
Missing or failed query embeddings retain lexical fallback.

Search hits, agent results, and Knowledge references include `scope`. Duplicate
titles remain distinct document IDs. Publication grants access to reference
material, not instruction authority. Platform snippets and document content use
structured untrusted-content nodes, with framing applied to model history.
Agents fetch only bounded search results and requested document windows.

The document list accepts an optional `scope=workspace|platform` filter. Counts
and pages use the same ownership and privacy predicate. Draft, withdrawn, and
deleted platform entries are absent from ordinary search, detail, lists, and
entity pickers. Resolution rechecks publication, including saved references.
Workspace mutations remain local, including for super admins. Explicit platform
management routes retain separate authority to inspect drafts.

Local URL and integration metadata remain available for processing and recovery.
When source access is not ready, detail reads omit canonical content and summary,
and search and pickers omit the source. This does not grant access to another
user's private entry or another workspace's metadata.

## Import and refresh lifecycle

A provider-neutral Knowledge Base source contribution, the Notion page
adapter, and the SharePoint file adapter provide bounded search, preview, and canonical Markdown
fetch operations through `IntegrationKnowledgeSourceDefinition`. Loader
validation requires declared resource types. `ProviderRead` exposes
`knowledge_source_supported`, `knowledge_source_resource_types`, and
`knowledge_source_browse_supported` without a provider-name branch.

Search and the optional `browse` operation return a
`KnowledgeSourceSearchPage` of items, an opaque `next_cursor`, and a
`hidden_count` of items on the page that can't be imported. Each item carries
the `external_id` that `preview` and `fetch` return, and two flags:
`importable` items can be previewed and imported, and `browsable` items can be
browsed into. A folder is browsable only, a file is importable only, and an
item such as a page with subpages can be both. A provider without `browse`
returns `404` from the browse route.

### SharePoint and OneDrive files

`integrations/sharepoint/knowledge_source.py` binds to `sharepoint_drive`
resources and uses the SharePoint file operations in
`integrations/sharepoint/operations/` through the connection's personal grant. The drive item ID is the `external_id`, and the drive is the
bound resource.

- **Source parsing.** A reference is `{"drive_id", "item_id"}`. A pasted
  SharePoint or OneDrive for work link is validated by host, and preview
  resolves it. A link to a file in another library fails with
  `library_not_selected` ("This file is in a library that isn't connected.").
- **Search and browse.** Search uses the drive search and returns supported
  files only; with no query it returns the library root's files. Browse
  returns subfolders and supported files, one page of up to 200. Files whose
  type the Files contract can't ingest, or that exceed
  `SHAREPOINT_FILE_MAX_DOWNLOAD_BYTES`, are hidden and counted in
  `hidden_count`, so an import never creates a document that can't ingest.
  The browse cursor is only the `$skiptoken` of Graph's next-page link, after
  the link is checked against the Graph host and the same children path.
- **Fetch.** Fetch reads item metadata first. When the `cTag` matches the
  stored `content_tag`, it returns `not_modified` with no download. Otherwise
  it downloads and converts the file, bounded to `KB_MAX_DOCUMENT_BYTES`, and
  stores the new `cTag`. A `403` or `404` is access loss, and a `423` is access
  loss with `error_code="protected"`. An oversized file fails with
  `too_large`, and an unsupported type with `unsupported_type`. The
  pre-authenticated download URL is never returned or stored.

Fetch receives the stored `meta.content_tag` as `content_tag`, but only when
the document has stored content and chunks. An adapter whose provider
reports a content-only version (such as a SharePoint `cTag`) returns
`not_modified=True` when the tag matches, and ingestion keeps the content and
chunk IDs, as it does for a URL `304`. A `not_modified` result with no stored
content is a transient error. Successful fetches store `content_tag` (up to
256 characters; longer tags are dropped) and `content_type` in `meta`, and
failure records keep both. `KnowledgeSourceAccessLostError.error_code`
defaults to `access_lost`; ingestion records the adapter's code in
`meta.last_error_code`. Integration documents bind through nullable
`integration_resource_id`, retain provider identity in `external_id` and
`external_url`, and track access with `source_sync_status` and
`source_synced_at`. URL and integration documents are the refreshable source
types.

### Access and ingestion

The import service creates private documents by default,
and ingestion resolves the creator's personal grant on a dedicated runtime
session carrying workspace and user context. The workspace-owned job session
remains workspace-only, and provider calls run after the dedicated session
commits. Import and ingestion revalidate workspace and source access after
provider reads before they persist content. Definitive access loss clears
canonical content and chunks before completing without retry, so document
reads return no cached content after definitive loss. Search excludes every
refreshable source that is not `ready`.

### Container import

`POST /kb/documents/from-integration-container` imports every source in one
container, such as a SharePoint folder. It takes `integration_resource_id`, a
`container` reference from a browse result, an optional `title` for the
notification, `recursive` (default `false`), `is_private` (default `true`),
and `keep_in_sync` (default `false`). It authorises as a single import does,
returns `404` for a provider without `browse`, records one audit event,
queues one `kb.import_integration_container` job, and returns `202` with the
`job_id`. With `keep_in_sync`, the route also remembers the container; see
[Synced containers](#synced-containers).

The job runs `services/kb/integration_sources/import_container.py`, which
needs no provider operation of its own. It pages the provider's `browse` on a
session that carries the actor's workspace and user context. It never calls
`preview` or `fetch`: the `external_id`, title, and URL come from the browse
result, and ingestion downloads each file. For each page, the walk runs these
steps:

1. It calls `browse` with no transaction open.
2. In one short transaction, it confirms the workspace is live, the actor
   still has write access, and the resource is still usable.
3. It takes a transaction advisory lock keyed on the resource, so two walks
   of one resource can't create the same document twice.
4. It skips each source that already has a live document with the same
   resource and `external_id`, creates the rest with `create_kb_document`,
   and records each document's create event.

With `recursive` set, the walk also enters each `browsable` item, so an item
that is both importable and browsable is imported and entered. The walk never
enters the same container twice, reads at most 100 browse pages, and goes at
most five levels deep. `KB_FOLDER_IMPORT_MAX_FILES` (default 200) bounds the
documents one import creates. Sources over the bound are counted, not
created, and a second import of the same container adds them because the
first import's documents are skipped.

The job has one attempt, because a retry would count the first attempt's
documents as already imported. When the walk ends, the actor receives one
`kb_folder_import_finished` notification. Its payload carries the `job_id`
and the counts `imported`, `already_imported`, `not_supported`, and
`over_limit`, with `incomplete` when the walk stopped at its depth or page
bound. A walk that stops early sets `stop_reason`: `write_access`,
`access_lost`, or `disconnected`. Documents created before the stop are
kept. A job that fails for another reason, such as a timeout, sends the same
notification with `stop_reason` set to `failed`.

### Synced containers

A synced container is a container whose new sources Praxis imports without
another request. It adds documents and never removes one. The feature needs
no provider operation: every check runs the container import walk, so any
provider with `browse` supports it.

`kb_synced_containers` holds one row per person, workspace, resource, and
container. The row stores the browse reference, a `container_key` (the
SHA-256 of the reference as sorted JSON), the title, `recursive`,
`is_private`, `last_checked_at`, and `last_status`. Row-level security shows
a row only to its creator in its workspace, like the personal resource it
reads through. A person can keep up to 25 containers in sync in one
workspace.

The following routes manage synced containers:

| Method | Path | Result |
| --- | --- | --- |
| `POST` | `/kb/documents/from-integration-container` with `keep_in_sync` | Imports the container and creates the row, or updates the caller's row for the same container with the new `recursive`, `is_private`, and `title` |
| `GET` | `/kb/synced-containers` | The caller's synced containers, each with its provider key and resource name |
| `POST` | `/kb/synced-containers/{id}/sync` | Queues a check now and returns `202` with the `job_id` |
| `DELETE` | `/kb/synced-containers/{id}` | Stops syncing and keeps every document |

The check and stop routes return `404` for another person's row and record
an audit event. A check needs workspace write access. Stopping needs only
membership, because it removes nothing.

A check is a `kb.import_integration_container` job with the row as its
subject, the row's creator as the initiating user, a fixed `content_hash`,
and no `membership_id`. The pending-job index therefore keeps at most one
waiting check per container. Checks start in three ways:

- `kb.reconcile_sources` queues a check for each live row whose
  `last_checked_at` is empty or older than
  `KB_SOURCE_REFRESH_INTERVAL_SECONDS`, oldest first, up to
  `KB_SOURCE_SCAN_BATCH_SIZE` rows for each pass. Creating a row sets
  `last_checked_at`, so the first scheduled check comes a full interval after
  the import.
- The check route queues one on request.
- A walk of a synced container that ends with sources left over
  `KB_FOLDER_IMPORT_MAX_FILES` queues the next check at once, so a large
  container catches up without another import. A walk that created nothing,
  or that stopped early, queues none.

A check differs from an import a person starts in these ways:

- It reads the container, `recursive`, and `is_private` from the row, and
  uses the membership the creator holds when it runs. A change to the row or
  to the person's access applies to a check that is already queued. A check
  whose row is gone ends with no work.
- It sends no notification when it finishes. When `last_status` moves from
  `ready` to a stopped state, the creator receives one
  `kb_folder_sync_paused` notification, and none while the status stays
  there.

Every walk of a synced container, including the first import, records
`last_checked_at` and sets `last_status` to `ready` or to the walk's
`stop_reason`. The scan retries a row in every status. A check that can't
authorise ends before any provider request, so a reconnected account or
restored write access recovers at the next check.

A document that someone deletes stays out. For a synced container, the walk
also treats a soft-deleted document as known and counts it in the outcome's
`removed` field. Before `kb.sweep_deleted` hard-deletes an integration
document, it writes the resource and `external_id` to
`kb_integration_source_exclusions`, and the walk skips those IDs too.
Importing that source on its own removes the exclusion. An import without
`keep_in_sync` ignores both and can import a deleted source again.

A file that moves out of a synced folder keeps its document, which still
refreshes by its provider ID. A file that is deleted at the provider becomes
**Source Unavailable** through the access-loss path.

### Uploads and extraction

An upload document reads the Markdown that `files.extract` made for its pinned
revision (see [Storage and files](storage-and-files.md)). Before ingestion
marks the document `processing`, it checks that revision's extraction job:

- While the job is `pending` or `running`, `kb.ingest_document` raises
  `JobDeferredError` and checks again 15 seconds later. Waiting doesn't
  count as an attempt, and the document stays **Queued**.
- Once the job has failed, or no job or text remains, ingestion records the
  reason on the document and raises `JobFailedError`, so it doesn't retry. A
  failure that retrying can't fix keeps the File's message, such as asking
  for a version with selectable text. Any other failure ends with "Choose
  Reprocess to try again."

`POST /kb/documents/{document_id}/reprocess` on an upload with no extracted
text queues a fresh `files.extract` for its revision, unless one is already
queued or running, and then queues ingestion, which waits for it. The audit
record's `extraction_retried` says whether it did.

### Source version

`kb_documents.source_version` changes whenever a write queues fresh
ingestion: a content edit or a reprocess. Ingestion records the version it
starts on and locks the document with a check on that version before each
write, including failure records. If the version has changed, the attempt
rolls back and ends without writing, and the follow-up job queued by the
edit ingests the new content. Platform documents keep their own
`meta.ingestion_version`, carried in the job payload.

### Management and reconciliation

`GET /kb/integration-sources/search`, `POST /kb/integration-sources/browse`,
`POST /kb/integration-sources/preview`,
`POST /kb/documents/from-integration`,
`POST /kb/documents/from-integration-container`, and
`POST /kb/synced-containers/{id}/sync` are editor-gated provider-neutral
management routes. Browse takes `integration_resource_id`, a `parent`
container reference (null for the root), a `cursor` of up to 2,000
characters, and a `limit` from 1 to 200 (default 50). Manual refresh uses
`POST /kb/documents/{document_id}/reprocess`. An ownerless, bounded
`kb.reconcile_sources` maintenance job uses `services/kb/reconcile_sources.py`
and `services/kb/ensure_reconcile_job.py` to select due URL and integration
documents, then coalesces ordinary workspace-owned `kb.ingest_document` jobs
with manual refreshes. The same pass queues a check for each due synced
container. Keep both job shapes unchanged so the pending-job
constraint continues to coalesce them; a refresh queued while one runs
becomes a single follow-up.
Successful and failed refresh attempts advance the source synchronisation
timestamp so persistently unavailable sources cannot monopolise later scans.
`KB_SOURCE_REFRESH_INTERVAL_SECONDS` controls the scan interval, and
`KB_SOURCE_SCAN_BATCH_SIZE` bounds each pass. URL refreshes use the shared
web fetch transport in `services/web/`, send stored validators only on the
first hop, and map `401`, `403`, `404`, and `410` to definitive access loss.
The transport rejects credentials and non-public addresses, pins each
connection to a vetted address while keeping the original Host and TLS server
name, revalidates every redirect, turns off environment proxies, and stops at
`KB_URL_MAX_BYTES`. `KB_URL_FETCH_TIMEOUT_SECONDS` bounds the whole fetch,
redirects included. The transport returns any HTTP status as a result; the
Knowledge Base adapter in `services/kb/utils.py` maps statuses to its own
errors. Other callers that check an address of their own use
`validate_public_url` and `pin_public_request` from `services/web/utils.py`.
For HTML pages, `convert_html_to_markdown` in `services/kb/utils.py` calls
`convert_document_to_markdown` with `web_page=True`. Inside the document
worker, `services/documents/markdown.py` prunes page chrome, converts the
page, then replaces images with their alt text and drops empty links before
the size bound.
Its patterns exclude brackets and parentheses so hostile markup can't make
them rescan; keep any new cleanup pattern linear.

## Import and refresh UI

The Knowledge Base import menu offers an integration provider only when the
provider catalogue declares `knowledge_source_supported` and the current user
has a usable personal connection. The provider-neutral flow selects one
available resource, then finds a source through one field, **Search or paste a
link**. Text searches the selected resource after a short pause, and a link
opens its preview: straight away when pasted into the empty field, otherwise
from the **Open This Link** row or Enter. It previews the bounded source and
reviews the import before submission. New imports default to **Private**;
turning that off must explain that everyone in the workspace can search the
document.

With the field empty, a provider that reports
`knowledge_source_browse_supported` shows a folder list, and any other provider
lists its sources through an empty search. The folder list has a breadcrumb
from the selected resource, opens a `browsable` item, previews an `importable`
one, and adds an **Import** button to an item that is both. **Load More**
follows `next_cursor`, and one line reports the `hidden_count` of the loaded
pages. The breadcrumb and the joined pages live in
`components/integration-browse-model.ts`. When more than one resource is
available, a menu beside the first breadcrumb switches between them, grouped by
account when the user has several connections. The picker stays mounted during
review, so **Back** returns to the same folder.

Each `browsable` row in the folder list also has **Import Folder**. It opens a
step with **Include Subfolders** (off by default) and the **Private** switch,
and no file count, because counting needs the whole walk. Starting the import
closes the dialog. The Knowledge Base page then shows an importing line and
refetches the document list every five seconds until a notification that
names the job arrives. `api/running-container-imports.ts` holds the running
imports in the query cache, so reloading the page drops the line; the
documents and the notification still arrive.

The same step has **Add New Files Automatically**, off by default, which
sends `keep_in_sync`. When the person has at least one synced container, the
Knowledge Base page header shows **Synced Folders**. It opens a dialog with
one row per container: its name, location, whether subfolders are included,
its privacy, when it was last checked, and a badge with one line of help when
its status isn't `ready`. The row menu has **Check Now**, for people who can
add documents, and **Stop Syncing**, which asks for confirmation and says the
documents stay. After **Check Now**, the dialog refetches the list every five
seconds until that row's last check time changes.

The copy names no provider's nouns: it says "source", "document", and
"location", and the sync badge reads **Source Unavailable** when access is
lost. The browser checks only that a pasted link is HTTPS; the provider's
`parse_source` decides which hosts it accepts. URL and integration documents
show their source synchronisation state and last-refreshed time in list and
detail views and use the existing reprocess mutation for **Refresh**. Keep
provider marks behind the integration registry and keep Knowledge Base
feature code independent of provider packages.
