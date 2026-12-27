<!-- docs/implementation/storage-and-files.md -->

# Storage and file contracts

Read this before changing storage provisioning, uploads, file revisions,
or file links. Backend paths are relative to `apps/api/`.

## Document attachment limits

The document attachment settings are defined as follows:

| Setting | Default | Purpose |
|---|---:|---|
| `MAX_FILE_SIZE_DOCUMENT` | `104857600` | Maximum raw upload size for documents. Configuration accepts up to `262144000` bytes. |
| `MAX_MULTIMODAL_DOCUMENT_BYTES` | `20971520` | Maximum PDF attachment size sent to a model as raw bytes. |
| `CHAT_ATTACHMENT_CONVERSION_TIMEOUT_SECONDS` | `60` | Maximum time for on-demand chat attachment conversion. Configuration accepts 5–300 seconds. |

The shared `convert_document_to_markdown` helper runs every conversion in the
[document worker pool or the compute service](document-tools.md#where-the-work-runs),
never in the API or jobs worker process. The worker has no secrets, a memory and CPU limit, and
the `DOCUMENT_TOOLS_TIMEOUT_SECONDS` deadline; timeout, cancellation, or the
memory limit kills it. `.docx`, `.pptx`, and `.xlsx` packages pass the
[zip pre-check](document-tools.md#pre-check) before AnyDoc opens them. Output is
bounded inside the worker before it returns. Files over
`DOCUMENT_TOOLS_MAX_SOURCE_BYTES` (100 MiB by default) aren't converted, even
when `MAX_FILE_SIZE_DOCUMENT` accepts the upload.

`convert_document_to_markdown_result` provides the same conversion with
`markdown`, `truncated`, and `source` fields. The worker records truncation when
it bounds the output; literal marker text does not imply missing content.
Both entry points accept `strict_utf8=True` to reject invalid UTF-8 text,
including HTML, inside the worker. The default replaces invalid bytes.
SharePoint opts into strict decoding; Outlook attachments retain replacement
decoding. Both use the result entry point for actual truncation state.
String-returning callers retain their existing contract. For byte caps smaller
than the marker, bounding returns only the marker prefix that fits. A zero cap
returns empty text; negative caps are rejected.

## Video and audio uploads and attachments

Workspace Files accept MP4 (`video/mp4`), QuickTime (`video/quicktime`,
`.mov`), and WebM (`video/webm`) video, and MP3 (`audio/mpeg`), M4A
(`audio/mp4`), and WAV (`audio/wav`) audio, such as a music track for video
clips. `MAX_FILE_SIZE_AUDIO` (default `104857600`, up to `524288000`) bounds
every audio File; the GCP deploy keeps it at or under the renderer's input
limit. Two settings bound video size:

| Setting | Default | Purpose |
|---|---:|---|
| `MAX_FILE_SIZE_SOURCE_VIDEO` | `4294967296` | Maximum size of a video a person uploads to workspace Files, and of a video the storage provider copies into Files (renderer outputs). Configuration accepts up to `21474836480` bytes, and at most 5 GiB with `STORAGE_PROVIDER=s3`. |
| `MAX_FILE_SIZE_VIDEO` | `104857600` | Maximum size of every other video, including any video the server writes from memory. Configuration accepts up to `524288000` bytes. |

For person uploads, the source limit applies only on storage providers that
sign direct uploads (`gcs` and `s3`). Azure and local storage relay uploads
through the API, so their workspace uploads keep `MAX_FILE_SIZE_VIDEO`. The
relay streams each body to storage instead of buffering it
(`put_object_stream`, create-only; a refused body leaves no object). On every
provider, an upload to a staging key, which is where the isolated services
write renderer outputs and edited documents, may use the full
`MEDIA_RENDERER_MAX_OUTPUT_BYTES`. Any other relayed upload may use the largest
of the agent file, document, video, audio, and
`AGENT_DATASET_MAX_CONVERSATION_BYTES` limits. Platform uploads keep `MAX_FILE_SIZE_VIDEO`, because
publication reads the whole revision. Upload confirmation hashes the object by streaming
and doesn't load a source video into memory. A signed upload URL must be used
within 10 minutes, but a Files upload's confirmation token lasts as long as
the pending upload (`FILES_UPLOAD_EXPIRY_HOURS`), so a long upload can still
be confirmed. Other asset tokens keep the 10-minute lifetime.
`create_file_with_revision` and `append_file_revision` reject content over
its type's limit in the file contract, so a tool can't write a video larger
than `MAX_FILE_SIZE_VIDEO` from memory. `reserve_file_revision` takes a size
and SHA-256 and checks the largest File of the type (`stored_max_size_bytes`).

Renderer outputs reach Files without passing through API memory.
`import_staged_object` copies a platform staging object into a workspace
bucket inside the provider, create-only and pinned to the ETag the API
checked: a GCS `rewrite` across buckets, an S3 `copy_object`, a block-by-block
Azure Blob copy, and a streamed file copy for local storage. It refuses any
source outside `platform/` and any destination outside a workspace bucket.
`create_file_from_stored_revision` then adds the File and revision for the
object at a committed reservation's key, after the caller has checked its
size and streamed SHA-256.

When the media renderer is available, every new workspace video or audio
revision starts `pending` until a background probe stores its duration,
dimensions, frame rate, codecs, audio presence, and rotation in the
revision's set-once `media_metadata`; without the renderer, they are `ready`
with no measurement. Chat takes audio attachments only where it takes video,
and the Files page previews audio with a player. File responses carry the measurement as `video`, and
`list_files`, `read_file`, and the chat attachment note describe it to the
model, with portrait recordings shown upright. For the probe's outcomes, see
[Video tools](video-tools.md#video-probe).

A revision a model made carries set-once provenance in `generation`: the
route, the catalogue and provider model, the provider's ID, the task, a
SHA-256 digest of the prompt or instruction, its settings, and for an edit
the revision it changed. File responses report
`ai_generated` for a File whose current revision has it, and the Files page
labels it **AI-Generated**. `generate_video` and `edit_video` write it; see
[Video tools](video-tools.md#generation).

Ingestible workspace revisions enqueue `files.extract`. The File moves from
`pending` to `processing` to `ready` or `error`. Each status write locks the
File and checks that the extracted revision is still current, so work for a
replaced revision can't relabel the newer one. A failed attempt keeps the
File `processing` while the job retries. After the last attempt fails,
including by timeout, the job's `on_final_failure` hook
(`services/files/fail_file_processing.py`) marks the File `error`.

Extraction and video probe jobs start as soon as the upload is confirmed, in the
API's [job lane](workers.md#which-process-runs-a-job).

`services/files/extract_revision_markdown.py` converts each revision with the
[document worker code](document-tools.md#where-the-work-runs). A PDF with no text layer
fails with a message asking for a version with selectable text.

A failure that retrying can't fix raises `ExtractionFailedError`, which fails
the job at once, without its remaining attempts. That covers a file that is
unreadable, password-protected, too large for the worker's memory, or has no
text layer. Its message is the File's
`processing_error` and says what to do next. The log keeps the worker's own
reason. When no document worker or compute instance comes free, the job raises
`JobDeferredError` and waits 15 seconds without using an attempt, so a large
batch of uploads queues instead of failing. A conversion that passes its time
limit raises `ExtractionTimedOutError` and retries, because a busy host can
cause it; after the last attempt the File says that preparing it took too
long. Any other error retries. Platform files (`files.extract_platform`)
convert through the same function and fail the same ways.

Gemini reads workspace video by `gs://` URI on Vertex with GCS
(`StorageProvider.model_input_uri`), or through a Gemini Files API upload when
the deployment uses `GOOGLE_API_KEY`. The upload's name, URI, and expiry are
cached on the revision in `gemini_file_*`, the one revision field that can be
replaced; purging a File deletes its uploads. See
[Video tools](video-tools.md#gemini-video-input).

Chat accepts a video attachment only when the deployment has
`cut_video_clips` or `find_video_moments`, which means the media renderer is
available. `GET /models/catalog` reports this check as
`video_tools_available`. Otherwise the composer refuses a picked or dropped
video before uploading it, the API refuses a video attachment on send, and
**Add to chat** in Files isn't offered for video. The refusals say "Video
can't be attached to messages yet. Upload it to Files instead." When the
check passes, the model receives a text note with the video's File id,
format, size, and measurement (or that it is still being prepared), never its
bytes. The uploader-controlled name sits inside the shared untrusted-content
frame with File and revision provenance.

## Storage providers and upload lifecycle

Storage goes through the `services/storage` provider abstraction.
`local_fs` is the local default; cloud providers (`gcs`, `s3`, `azure_blob`)
must stay behind the `StorageProvider` contract, with their SDKs as
optional extras (`gcp`, `aws`, `azure`). Public assets stay in one shared
public bucket; managed avatar/icon keys retain their existing `users/...`
and `workspaces/...` roots, so deployment URLs and public-access policies
must not insert an extra prefix. Every workspace-private key must use
`workspaces/{workspace_id}/...`
and resolves unconditionally to that workspace's dedicated bucket/container.
GCS bucket creation must pass the configured immutable
`GCS_WORKSPACE_BUCKET_LOCATION`; provisioned GCS workspace buckets retain
object versioning and a 30-day soft-delete policy alongside uniform access
and public-access prevention. Their signed-upload CORS policy is converged
from the explicit `ALLOWED_CORS_ORIGINS` allowlist; GCP bootstrap applies the
same policy to the shared public-assets bucket. GCS client ADC must explicitly
request the `cloud-platform` OAuth scope so metadata-server credentials can
call IAM `signBlob`; the runtime service account must also retain Service
Account Token Creator on itself. S3 workspace buckets use the
account-regional
namespace and derive their physical name from the configured prefix, compact
workspace UUID, `AWS_ACCOUNT_ID`, and `AWS_REGION`; retain ownership controls,
versioning, HTTPS-only policy, blocked public access, and the encryption
baseline when changing S3 provisioning.
Workspace creation enqueues `storage.provision_workspace_bucket`, while
first writes and signed uploads retain an idempotent provisioning backstop.
The backstop inspects the bucket once per API instance. GCS and Azure write
settings only when they differ from the baseline, so a hardened bucket gets no
write. When GCS rejects that write because another instance changed the bucket
first, the provider reads the bucket again and fails unless every baseline
setting is in place. S3 does the same for CORS rules, the HTTPS-only policy, and tags, and
re-applies public access block, encryption, ownership, and versioning each
time.
Cloud identities must be able to inspect, create, harden, and read/write
bucket tags or labels without discarding provider- or operator-owned values.
Direct-upload grants target unique temporary keys only; confirmation
validates and conditionally promotes bytes to a distinct create-only durable
key. Upload capabilities bind the exact client-declared byte length; Azure
uploads use the bounded signed API relay because Blob SAS cannot constrain
request size. Managed asset and skill-document grants persist consumption
state so confirmation is replay-safe and crash-idempotent, and the storage
sweeper deletes expired unconfirmed objects and grant rows. File-folder
deletion remains synchronous only for at most 100 live files; reject larger
folders before locking their files, and keep the folder-level audit's file ID
sample bounded while per-file deletion events retain the complete audit trail.
For a clean local reset from the repository root, remove
`apps/api/.local/storage` and re-upload development files; there is deliberately
no compatibility read path.

## Internal tool-result snapshots

Oversized structured read results reuse private File revision storage with
`is_tool_result = true`. Each snapshot contains the complete returned JSON,
including provider limits, account identity, errors, and every returned row.
It has no folder. Files listings, name searches, entity-picker searches,
processing counts, and automatic conversation-file prompt listings exclude
these snapshots. Explicitly created documents and deliverables remain visible.

A conversation reference pins the initial revision. Authorised reads by
reference, downloads, and document tool reads reuse the existing File paths. Retained text reads use the shared untrusted-content framing
with server-derived File and revision provenance. Hidden storage is a
discovery distinction, not a privacy scope:
workspace access and row-level security still govern each lookup. The File
audit records the source tool, call, conversation, run, revision, and hash.
No raw tool data enters that audit record.

Report tool cards contain **Open complete result**, its loading and retry
controls, and completion status alongside the counts and table.
It fetches the snapshot's original immutable revision through the existing
workspace-authenticated revision list and content routes. The browser validates
and renders the complete JSON through the same provider presenter, including
pagination, copy, and CSV export. It does not send the operator to raw JSON or
add the snapshot to Files discovery. Loading failures leave the preview visible
and offer a retry. The preview and model history remain bounded independently
of the expanded browser table.

The smaller of `MAX_FILE_SIZE_DOCUMENT` and `MAX_FILE_SIZE_AGENT_FILE`
bounds each snapshot. The caller's transaction owns the File, reference,
and audit writes. Before storage I/O, `reserve_file_revision` commits only
cleanup ownership in an isolated tenant session. The caller locks that
reservation until the File transaction settles. Interrupted writes finish
before cancellation releases the lock. Rollback leaves an unconsumed
reservation for the upload sweeper, including when immediate deletion is
unavailable. A committed File consumes the reservation atomically, so a lost
commit response cannot cause cleanup to delete its bytes.
Existing File storage accounting and retention rules apply, including
normal cleanup after deletion. Snapshots have no scratch expiry and do not
expire between follow-up turns. Downgrading the internal-result marker
requires removing retained snapshots explicitly; downgrade does not expose
them in the document library or delete them automatically.

## Platform-private storage

`StorageBucket.PLATFORM_PRIVATE` resolves `platform/...` keys to a dedicated
deployment-owned private bucket or container. `StorageBucket.PRIVATE` keeps
its workspace namespace and per-workspace resolution. Pass the complete
`StorageObjectRef` through operations; a key alone does not identify a bucket.
Same-bucket promotion preserves create-only destination writes and source
validation. GCS promotes with object rewrite and follows rewrite tokens
until the copy completes, because a large or dual-region copy can need more
than one request.

`create_signed_bounded_upload` signs a create-only upload of a private object,
bounded by a maximum size rather than an exact one. The isolated services write
outputs whose size isn't known in advance through it: the media renderer under
`platform/media-staging/<workspace id>/<request id>/`, and the
[compute service](compute-service.md#api-client) to a dataset's own key in the
workspace's bucket. It refuses public assets. GCS signs an
`x-goog-content-length-range` header, local storage accepts a `bounded=1`
upload whose signature covers that flag, and Azure and S3 refuse it until the
services have adapters for them. The size bound at signing is best effort: a
provider that can't sign a range may omit it. The guarantee is the caller's
check of the stored object's size before trusting it, which
`run_media_operation` and `run_compute_operation` make for every output. The GCP bootstrap deletes
staging objects after a day. See [Video tools](video-tools.md#other-clouds).

`services/storage/copy_object.py` copies pinned content between workspace-private
and platform-private storage. Domain callers must persist the destination
identity for retries, serialise writes to it with resource locks, and supply an
authorisation callback. The callback checks source visibility and destination
write authority before any storage access and again before promotion. Owning
services retain transactional audit and database writes; the File workspace-copy
route uses this contract.

Copies verify the expected size and SHA-256 digest, reject public storage, and
write a fresh create-only destination. Source metadata is omitted and copies
use `private, no-store`. Reads enforce a 262,144,000-byte ceiling before buffer
growth. The byte-oriented provider contract buffers at most that payload plus
its conversion copy and bounded stream chunks; input is released before
promotion. No unbounded whole-object reads are used by the copy service.

Temporary keys derive from the destination identity under `copy-staging/` in
the destination namespace. Cleanup waits for writes to finish even after
cancellation. Retrying the same destination validates existing content and
removes a stage left by process interruption or a failed deletion. Callers must
retain that identity until completion or explicit cleanup; there is no separate
copy-stage sweeper. A lost promotion response can recover the complete object
without overwriting or deleting it.

Cloud adapters require these settings when platform storage is used:

| Provider | Setting |
| --- | --- |
| GCS | `GCS_PLATFORM_PRIVATE_BUCKET` |
| S3 | `S3_PLATFORM_PRIVATE_BUCKET` |
| Azure Blob | `AZURE_STORAGE_PLATFORM_PRIVATE_CONTAINER` |

An empty value fails before provider I/O. The configured name must differ
from the public resource and must not start with `WORKSPACE_BUCKET_PREFIX`
followed by `-`, which is reserved for workspace buckets. Platform storage
never provisions a workspace bucket or adopts public cache defaults.

Local development uses separate `platform_private/` object and metadata
roots. Signed downloads use the existing private route with an explicit
`bucket` query value; the signature binds the class, key, expiry, and download
options. Upload signatures also bind content type and exact declared size.
Changing a capability's namespace or class fails. Public routes cannot read
platform bytes. Local filesystem storage remains local-only.

GCP bootstrap creates and hardens the platform-private bucket alongside the
public-assets bucket, retaining the explicit `ENV_FILE` and typed approval
gate. Local filesystem storage creates its separate platform roots on demand.
S3 and Azure create and harden their configured platform resource before the
first platform write, signed upload, or promotion. Successful provisioning is
cached per provider instance. Failed hardening blocks the write and retries
on the next attempt.

S3 uses the configured globally unique bucket name and `AWS_REGION`, with the
same blocked public access, ownership controls, encryption, versioning,
HTTPS-only policy, and browser CORS allowlist as workspace buckets. It preserves
operator policy statements and tags, adding `praxis-platform=true`. Azure
creates a private container, disables public access on an existing container,
and preserves metadata and stored access policies, adding `praxis_platform=true`.
Grant the runtime identity the corresponding provisioning and object permissions
on this resource as well as workspace resources. For Azure, configure
account-level encryption, secure transfer, blob versioning, and retention before
deployment; container provisioning does not manage those
settings. If browsers read signed Blob URLs directly, configure Blob service
CORS with the explicit application origin allowlist. Uploads use the signed
API relay and its existing CORS policy.

Provider contracts are verified with deterministic doubles. Live GCS, S3, and
Azure verification remains pending.

## Platform upload and maintenance services

The File upload and confirmation services accept an explicit platform scope
from an authorised caller. They check super-admin authority before opening a
maintenance transaction. The ordinary HTTP upload routes retain workspace
scope. Explicit platform management routes use `/files/platform`.

Platform grants bind the creator, unique staging key, storage class, persisted
grant ID, and intended File revision. Confirmation checks the exact declared
size before create-only promotion. It consumes the grant and commits the draft
revision with a strict global audit event. A retry can recover promoted bytes
after a database failure. Replacement revisions leave the published pointer
unchanged. Platform Files have no folder and do not count towards workspace
storage usage. Workspace confirmation also checks the persisted declared size.
Platform replacements create a fresh revision even when the bytes match, so
confirmation can restart failed processing and retain its publication intent.

Ingestible platform revisions enqueue `files.extract_platform` with the
initiating user's concurrency ownership. The handler verifies their live
super-admin authority before maintenance access. Conversion reads bounded
bytes outside the write transaction. A locked recheck of the parent, current
revision, content hash, and publication state prevents stale, deleted, or
withdrawn work from persisting. A failed attempt leaves the File `pending`;
the same final-failure hook marks it `error` after the last attempt.

Extraction publishes only when platform confirmation explicitly requests
`publish_when_ready`. The request defaults to false and is unavailable on the
workspace confirmation route. Ready text and media publish in the confirmation
transaction. Documents retain the intent in their extraction job and publish
the pinned revision only after successful extraction, even if the browser closes.
The worker rechecks live super-admin authority and the parent revision under
lock. Publication verifies source bytes and writes strict global audit evidence
in the same transaction. Failed processing or audit leaves the draft unpublished.
Withdrawal cancels pending publication intent under the same parent lock.

Extraction uses a deterministic, create-only Markdown object. A retry validates
existing bytes before adopting an output left by a failed database transaction.
Interrupted storage writes are cleaned while the parent lock remains held.

Worker startup ensures two explicit maintenance jobs. Each
`platform.files.sweep_deleted` pass processes at most 100 revisions across
expired File tombstones, including unrecorded deterministic extraction outputs.
Live platform Knowledge Base pins prevent purge. Each
`platform.files.sweep_uploads` pass processes at most 100 expired grants,
removing staging and unreferenced promoted objects. Provider deletion failures
retain database evidence for retry. The workspace File and knowledge sweepers
exclude platform rows. Neither platform job accepts tenant or user ownership.

## Platform File management API

Every `/files/platform` operation requires an authenticated active workspace
membership and configured super-admin authority. Read-only workspace membership
is sufficient for a super admin. Services check authority before committing the
request transaction and opening maintenance access. Tenant File routes and
agent tools admit published platform Files through tenant visibility checks.

The management API exposes these operations:

| Method | Path | Result |
| --- | --- | --- |
| `POST` | `/files/platform/uploads` | Upload grant for a draft or replacement selected by `file_id` |
| `POST` | `/files/platform/uploads/confirm` | Confirmed immutable draft revision |
| `GET` | `/files/platform/` | Bounded list of live drafts and published Files |
| `GET` | `/files/platform/{file_id}` | Draft metadata and the published revision ID |
| `PATCH` | `/files/platform/{file_id}` | Name and description update |
| `GET` | `/files/platform/{file_id}/revisions` | Bounded revision history |
| `POST` | `/files/platform/{file_id}/restore` | Independent draft revision referencing earlier immutable bytes |
| `POST` | `/files/platform/{file_id}/publish` | Atomic publication of the reviewed current revision |
| `POST` | `/files/platform/{file_id}/withdraw` | Removed publication visibility |
| `DELETE` | `/files/platform/{file_id}` | Tombstone for the existing retention worker |
| `GET` | `/files/platform/{file_id}/content` | Bounded text in a JSON response |
| `GET` | `/files/platform/{file_id}/preview` | Bounded image, video, or PDF bytes |

Publication requires `expected_current_revision_id` to match the locked parent,
ready processing, and stored bytes matching the confirmed size and digest.
The revision marker, published pointer, and strict global audit commit together.
Audit failure rolls back the operation. Replacement uploads and restoration
advance only the draft pointer. Withdrawal retains historical publication
markers and hides all revisions through the parent visibility boundary.
A replacement or restore after withdrawal clears the inactive published pointer
so its fresh draft can process. Earlier publication markers remain intact.
Extraction ignores metadata-only edits when checking the conversion snapshot;
revision identity and publication state still guard persistence.
Metadata edits preserve the extension and reject folder, ownership, and
publication fields. Deletion retains bytes for the existing cleanup worker.

Content and preview requests accept an optional `revision_id`, check its parent
and platform ownership, and authorise every fetch. They return no signed URL
and use `Cache-Control: no-store`. Binary previews add `nosniff` and a restrictive
sandbox Content Security Policy. Admin details use authenticated content reads,
sandboxed HTML previews, and temporary media URLs that are revoked
when the preview closes. Ingestible documents, including PDFs, use bounded stored
Markdown in admin previews. Downloaded bytes and
previously issued signed capabilities retain their existing recall limits.

## Published Files in workspaces

Tenant File lists, details, revision content, previews, and downloads admit
published platform Files alongside workspace Files. Revision reads validate
the parent and publication marker. Platform summaries use the published
revision, including its size, type, hash, and ready processing state. Draft
replacement metadata stays outside tenant responses. Withdrawal or deletion
hides every revision from fresh reads and signed-link creation. Existing
signed capabilities retain their bounded lifetime.

`POST /files/{file_id}/preview` returns a 10-minute signed inline URL for an
image, video, or PDF without recording a read audit event. An optional
`revision_id` previews one of that File's visible revisions, so approval
cards and upload receipts show the reviewed bytes. A revision of another File
returns not found. A thumbnail whose URL fails to load, for example
because it expired before a lazy image loaded, requests one new URL for the
same revision.

`POST /files/{file_id}/html-view` signs a view of the current or selected
`text/html` revision and records a file read audit event with source
`html_view`. Other types return a validation error, and the media preview route
above still refuses HTML. The URL runs the page at
`/artifacts/files/{file_id}/{revision_id}` on the artifact origin
(`ARTIFACT_ORIGIN`, or `APP_BASE_URL` when that is empty). It binds workspace,
File, revision, and expiry, lasts `ARTIFACT_VIEW_URL_TTL_SECONDS`, and is
served cookie-free with the HTML Artifact headers below. The file detail view
frames it, so the page's scripts, downloads, printing, and new-tab links work.
HTML without a stored revision, such as a partial `read_file` result or a
platform draft under review, shows through the read-only email preview page
without its scripts.

Conversation attachments pin the platform revision when the reference is
created. Reattaching the same File preserves its pin. Attachment conversion,
prompt metadata, `read_file`, and the document tools honour that pin after a
later publication. Workspace attachments retain their existing current-revision
behaviour. References and target identifiers belong to the consuming workspace;
another workspace cannot discover them. File tools and entity search use the
same publication boundary. Platform content retains the existing untrusted
content framing.

`read_file` wraps published platform text and extracted Markdown in the shared
untrusted-content node with File and revision provenance. Byte offsets and
limits apply to the source text before framing. The transcript decoder displays
the text, and the model receives the existing untrusted-content delimiters.

Ordinary mutations, replacement uploads, restores, and folder moves reject
platform targets with an instruction to make a workspace copy. Agent writes
and code outputs retain workspace ownership, including during a super-admin
conversation.

`POST /files/{file_id}/copy` requires an active workspace editor and accepts
`revision_id` and `request_id`. The revision must be published under a live,
published platform parent. Retain the request ID when retrying the same copy;
use a fresh ID for a separate copy. The result has a fresh workspace File
identity and one revision. It carries no source history, references, grants,
or private provenance. Document copies use local extraction rather than copying
derived Markdown. A strict workspace audit records the source platform
File and revision. Later source publication or withdrawal leaves the copy
independent.

Copy operations reserve a deterministic destination through the existing upload
records before storage work. A scoped maintenance lock holds only the already
authorised platform parent; tenant writes and live editor checks remain in the
workspace session. The source lock covers the destination and audit commit,
so publication and withdrawal cannot change source authority midway through a
copy. Failed database writes can recover the same bytes on retry. Expired,
unconsumed reservations retain cleanup ownership of the destination and copy
stage; failed deletion retains the reservation for another pass.

In **Files**, the scope tabs read **All**, the workspace name, and **Shared**.
The filter applies before pagination and totals. At the workspace root, folders
and files form one list sorted together by the chosen column (most recently
updated first by default) and paged 10 rows at a time; folder views contain
workspace Files only. Name sorting uses case-sensitive Unicode code-point order
in both the API (`COLLATE "C"`) and the browser merge. Every tab shares the same
columns; the selection column
stays empty for shared files. Each row shows the type and description under the
name. Search results also show the folder. Processing and failed states appear beside
the name; ready files carry no status badge. **Search files** matches names
across every folder, including in the **Shared** tab, and hides folder rows
while a query is active. Selecting files reveals **Move to Folder…** and
**Delete** for the selection, and the
header checkbox selects every workspace file on the page. Dropping files
anywhere on the page uploads them to the open folder or the root. **Shared**
badges identify platform material. Published shared details offer **View**,
**Download**, and **Make a workspace copy** for workspace editors. Copies open
as independent local Files. Shared Files have no rename, restore, or move
action in the ordinary detail or table. Only super admins in the **Shared** tab
can delete them, from the row menu or the details, including failed uploads.

For supported documents and images, **Add to chat** opens a new conversation with
the File ready in the composer. Choose an agent and enter a message before
sending. The route checks fresh File access before preparing the attachment;
the normal send path pins the published revision when it accepts the File.
Editable text, including HTML, supports attachments. Video and audio do on
deployments with video tools.

Super admins upload directly through **Upload Files** in the **Shared** tab.
The tab states that uploads become available in every workspace after processing.
Confirmation opts into durable automatic publication. It does not require a
separate review or Publish action. Super admins see pending and failed files
through the paginated management list, with the same supported sort fields as
the tenant list. Other members see published files only. Admin details show
processing status, authenticated previews, and **Delete** until publication, then
expose the ordinary viewing, attachment, workspace-copy, and delete actions.

Workspace read-only membership does not remove super-admin upload authority.
Read-only members can browse workspace folders and files, but have no upload,
folder management, selection, rename, restore, or delete controls.
Platform upload confirmation invalidates management and tenant File caches;
processing queries poll until completion. Management queries remain separate
from tenant File caches. The management API retains explicit draft creation,
publication, and withdrawal for other callers. There is no separate management
popover. Uploads outside the Shared tab retain workspace ownership.


### SVG Files

An SVG is a document that can run scripts and load other resources, so Files
stores one only after cleaning it. `services/files/svg.py` parses the SVG with
`defusedxml`, which refuses entities, and keeps an allowlist of drawing
elements. It removes scripts, style sheets, links, `foreignObject`, animation,
event handler attributes, and every reference outside the file. An `image`
element keeps only an embedded PNG, JPEG, or WebP. Paints, clips, masks, and
filters keep only references to elements in the same file. Cleaning refuses
an SVG over 2 MB, one with more than 20,000 elements, and one nested more than
64 levels deep, and runs off the event loop.

The file contract marks `image/svg+xml` as `server_written`. Three boundaries
enforce that:

- `create_file_with_revision` and `append_file_revision` refuse SVG content
  that cleaning would change, so every server write path stores cleaned
  content only.
- Upload requests for SVG are refused, because a direct upload reaches storage
  without passing through the API.
- A File can't be created from an SVG object already in storage.

Provider bytes are never cleaned, so an SVG email attachment or SharePoint
file can't be viewed in the conversation or saved to Files.

Only `generate_vector_image` writes SVG Files. The web app shows one as an
image, never as inline markup. Image tools, video tools, and chat attachments
take raster images only and refuse an SVG. `read_file` returns an SVG's markup as
text, because models can't take an SVG as a picture. Uploading an SVG is
pending.

## Runtime file references

User-facing workspace File links use the stable Markdown target
`/files?fileId=<uuid>`. Runtime instructions require agents to use that target
when a tool returns a File reference and forbid bare download labels.
Artifact references use `/artifacts/<uuid>` and must not use File targets.

## Frontend file links

Conversation Markdown treats `/files?fileId=<uuid>` as an authenticated
download action: clicking it mints a fresh signed URL through the Files API.
If the ID belongs to an artifact instead, the link opens that artifact's
management page after the Files API reports that no file exists.
Other internal and external Markdown links retain their normal behaviour.

The Files page keeps folder scope in the `folder` search parameter;
folder-scoped paging, sorting, file detail deep links, uploads, and single and
bulk moves preserve that scope. Table selection is local to the current folder
and page and clears after a successful move.

## Files in shared chats

Workspace chat sharing publishes saved display content without granting file,
Artifact, or provider permissions. Shared transcripts keep stable File and
Artifact references and obtain downloads through the existing access checks.
They do not persist additional signed URLs or fetch through the chat owner's
personal connections. Missing content shows an unavailable state.

Stopping chat sharing does not revoke independent workspace file access,
downloaded copies, or previously issued download URLs.

## Platform Artifact management API

The `/artifacts/platform` routes require an active workspace membership.
Super admins publish a reviewed workspace version into a separate platform
Artifact. Only the selected bytes are copied through the bounded private-storage
copy operation. Source workspace, Artifact, and version IDs appear only in the
restricted audit event. The published resource has no source history, agent,
conversation, run, or anonymous share.

The API exposes these operations:

| Method | Path after `/artifacts/platform` | Result |
| --- | --- | --- |
| `POST` | `/from-workspace/{artifact_id}` | Independent published Artifact from the selected workspace version |
| `GET` | `/` | Super-admin summaries with version counts, a total, and bounded pagination |
| `GET` | `/{artifact_id}` | Super-admin detail with the latest 100 versions |
| `GET` | `/{artifact_id}/content` | Authenticated, bounded version text with `private, no-store` |
| `PATCH` | `/{artifact_id}` | Immutable edit, immediately published when the parent is published |
| `POST` | `/{artifact_id}/restore` | Immutable restore under the same publication rule |
| `POST` | `/{artifact_id}/publish` | Super-admin publication of the reviewed current version |
| `POST` | `/{artifact_id}/withdraw` | Super-admin withdrawal of all versions from tenant visibility |
| `DELETE` | `/{artifact_id}` | Super-admin tombstone for bounded retention cleanup |

Initial publication accepts `version_id`, `expected_current_version_id`, and
`request_id`. The selected version can be historical, but the reviewed current
version must still match. Retain the request ID and payload when retrying.
An unpublished destination and revision reserve the object identity before
copying. Failed copies and publication audits leave this reservation available
for retry or explicit deletion. Withdrawal requires an earlier publication;
delete an unpublished reservation to cancel it. A retry cannot resurrect a
withdrawn or deleted publication. Source and destination locks protect the copy
and publication.

Editing, restoration, and publication require `expected_current_version_id`.
Owners, admins, and members can edit or restore a published platform Artifact
through these explicit human management routes. Each save advances both version
pointers, marks the immutable revision published, and writes strict global audit
in the same transaction. Read-only members cannot save. Super admins can manage
drafts even through a read-only workspace membership. Editing a withdrawn
Artifact leaves it withdrawn until explicit publication.

Services recheck and lock the active user, workspace, membership, and parent
before saving. A conflicting version returns a review-required conflict.
Editor save responses omit never-published versions and their restoration-source
IDs. Tenant row-level security and ordinary workspace mutation services remain local.
The management content endpoint returns JSON text without a signed capability.
Management previews of HTML drafts show through the read-only email preview
page, so their scripts don't run until the version is published.

Publication accepts the existing text Artifact types and rejects declared linked
assets in HTML, CSS, Markdown, and Mermaid. Embed supported raster images and
fonts instead. The validator does not fetch links or prove arbitrary JavaScript
data flow. Inline scripts retain the existing sandbox and Content Security Policy
network boundary. CSV content remains inert text. Anonymous sharing rejects
platform targets, including requests from super admins.

Before writing edit or restore bytes, the service commits a
`platform.artifacts.cleanup_object` reservation, then releases its maintenance
connection. The save uses a separate transaction to recheck live authority and
the expected version under lock. It locks the unclaimed reservation until commit
or rollback. If cleanup has already started, the save returns a conflict before
writing bytes. A save holds at most one maintenance connection at a time.

After a five-minute grace period, cleanup locks the parent and removes that one
object only when its revision did not commit. This retains cleanup ownership
across rollback, process interruption, and an ambiguous commit response. Failed
deletions use the generic job retry contract. Successful revisions retain their
bytes.

Worker startup ensures `platform.artifacts.sweep_deleted`. Each pass purges at
most 100 revisions from expired platform tombstones, removing dependent restored
versions first and preserving database records when storage deletion fails.
It also removes each revision's deterministic copy stage. The sweep uses
`FILES_DELETED_RETENTION_DAYS` and `FILES_SWEEP_INTERVAL_SECONDS`, shared with
private File retention. Workspace artifacts remain outside this maintenance job.

Failed orphan-cleanup jobs remain outside ordinary terminal-job
retention. Their payload retains the object identity after automatic retries are
exhausted. Successful cleanup jobs follow normal job retention.

## Published Artifacts in workspaces

Tenant lists, details, version content, and entity discovery admit published
platform Artifacts alongside workspace Artifacts. The optional `scope` filter
applies before list pagination and totals. Summaries expose the published
version pointer and count only published versions. Detail history is bounded
to 100 visible versions. Never-published versions and restoration-source IDs
stay outside tenant responses. Historical published versions remain readable
while the parent remains published. Withdrawal and deletion block fresh reads.

`ARTIFACT_MAX_CONTENT_BYTES` limits each Artifact's content to 10 MiB
(10,485,760 UTF-8 bytes) by default, for creation, edits, and platform copies.

## Artifacts web UI

The Artifacts page is a gallery of cards. Each card shows a preview of the
current version, the title, the kind, when it changed, and a **Shared** badge
for platform content, and opens the detail page. Search, the **All**,
workspace, and **Shared** filter, the **Kind** filter, the **Sort** menu, and
pagination live in the URL and apply on the server.

The page names each kind in plain words. The stored `artifact_type` values keep
their names:

| `artifact_type` | Kind |
| --- | --- |
| `html` | Page |
| `markdown` | Document |
| `mermaid` | Diagram |
| `csv` | Table |
| `image-ref` | Image |
| `widget` | Widget |

A card loads its preview once it is within a screen of view. A Page card
frames the signed view URL with an empty `sandbox` attribute, so no script runs
and the frame takes no click. A card still loads the document's own markup, so
the open routes of a plain HTML Artifact in the
[threat model](../architecture/threat-model.md) apply to a card as they do to
the detail page. A Widget card frames nothing: a widget draws itself from data
it reads only on Home, so the card shows the widget's shape and the accounts it
reads. The other kinds draw the saved content with the app's own renderers, and
a Document card draws only the start of a long document.

In the **Shared** filter, super admins see the management list instead: a
table that includes **Withdrawn** and **Unpublished** rows that other members
cannot read. That list has a fixed order and no search, kind filter, or sort.

The detail page puts the Artifact first. One header row holds the link back to
the list, the title, the version menu, and the actions. The preview takes the
rest of the page height. One line under it names the kind, the agent that made
the Artifact with a link to its conversation, the last change, and the version
count. A shared Artifact has one line under the header with its badges and who
can change it. A Page that shows live data has a **Live** badge on its card and
beside its title, and **What This Uses** in the line under the preview. It has
no **Share**, **Publish**, or **Open In New Tab**; see
[Artifacts that show live data](artifacts.md). When you select an earlier version, **Restore** joins the
header and the diff against the current version follows the preview.

**Full Size** opens `/artifacts/{id}/view`, which shows the selected version
alone in the app's main area under a slim title bar. A widget has a fixed size,
so it has no full-size view and that address returns to the detail page. A
management draft has none either. **Open In New Tab**, in the header's menu,
opens the signed view for a workspace Artifact or a published shared one.

**Share** opens a dialog that creates a link to the current version and lists
the Artifact's links, where you can revoke one. Workspace editors see it on
workspace Artifacts other than widgets.

Read-only members and members without edit authority see no write controls.
Workspace owners, admins, and members see **Edit** and **Restore** on published
shared Artifacts. The edit dialog and the restore confirmation state that the
saved version becomes visible to every workspace immediately. A stale-version
conflict keeps the typed text in the editor and offers **Reload** to review the
latest version before saving again. Markdown Artifacts edit as a document in
the shared Markdown editor; other types edit as source text. Editors also see
**Make a workspace copy**, which copies the displayed version and opens the
local copy in the editor. The copy request retains its request ID across
retries.

Super admins see **Publish to platform** on workspace Artifacts. The dialog shows
the title, the selected version, the sandboxed content preview, and the audience
statement "Available in every workspace on this deployment." Submission sends the
reviewed current version; a stale review returns a conflict message. Publication
opens the new shared Artifact through the management read path, where
**Publish**, **Withdraw**, and **Delete** carry the same audience reminder.
Withdrawn Artifacts stay on the management read path until published again.
Platform mutations invalidate Artifact caches across workspaces in the browser.
Each workspace refetches its access state; management responses never seed tenant
caches after a workspace switch. Workspace copies invalidate only the destination
workspace. Anonymous share links remain workspace-only.

Artifact view URLs use a `v2` signature that binds the requesting workspace,
resource scope, Artifact ID, version ID, and expiry. Serving verifies that
signature before establishing tenant context, then checks the exact visible
parent and revision. Platform bytes use `PLATFORM_PRIVATE`. The separate host,
Content Security Policy, sandbox, MIME checks, and `no-store` headers retain
their existing behaviour.

HTML Artifacts are served with `sandbox allow-scripts allow-downloads
allow-popups allow-popups-to-escape-sandbox allow-modals` and never
`allow-same-origin`, so the page keeps an opaque origin. Scripts run, files the
page builds (such as a CSV export) download, `window.print()` works, and links
open in a new tab. `allow-downloads` lets a script start one download without a
click; `connect-src 'none'` means it can only hold data the page already has.
`allow-popups-to-escape-sandbox` lifts the sandbox only on the new tab, which
can't reach the app through `window.opener`. In-app previews frame the signed
view URL with the same `sandbox` attribute instead of a `srcdoc` document,
because a `srcdoc` frame inherits the app's `script-src 'self'`. The browser
mints one URL when the preview mounts and never reloads it, since a reload
would wipe what the person has done on the page. The app's `frame-src` allows
only `/artifacts/view/` and `/artifacts/files/` on the API origin and
`WEB_ARTIFACT_ORIGIN`, which the GCP deploy sets from `ARTIFACT_ORIGIN`. The
development server sends the same `frame-src`. If you set `ARTIFACT_ORIGIN`
locally, set `WEB_ARTIFACT_ORIGIN` in `apps/web/.env` to the same value.
Widgets have a narrower sandbox; see [Home widgets](home-widgets.md). Version 1 view URLs are rejected; clients obtain a
fresh URL through the authenticated API. Anonymous platform sharing remains
forbidden. Previously delivered bytes cannot be recalled.

**Open** and share links show Markdown and CSV Artifacts as a page.
`services/artifacts/render_document.py` renders Markdown with `markdown-it-py`
(CommonMark with tables and strikethrough) and cleans the result with `nh3`,
which keeps `text-align` on table cells and no other inline style. CSV becomes
an escaped table with the first row as headings. The render runs in a worker
thread, and Markdown over 1 MB opens as escaped source text, because parsing
takes about a second per megabyte. These pages are
served as `text/html` with `default-src 'none'; style-src 'unsafe-inline';
img-src data:` and a bare `sandbox`, so no script runs and nothing loads from
the network. `download=1` still returns the stored file as `text/plain`.
Mermaid Artifacts open as source text.

`list_artifacts` and `read_artifact` identify scope and return the published
version ID. Platform content uses the shared untrusted-content node. The
conversation decoder presents its bounded text through the existing Artifact
preview. `update_artifact` accepts a published platform target when the
requesting user has live edit authority. It requires the version from the
preceding read as `expected_current_version_id`. Saves use the same explicit
platform service as direct edits and immediately publish the immutable version
with strict global audit. Delegated runs retain the requesting user. Approval
waits preserve the selected version; resumed saves recheck live membership,
publication, and concurrency. Existing tool policies and run envelopes apply.
Agent creation and generated output remain workspace-owned.

`POST /artifacts/{artifact_id}/copy` requires a live workspace editor and takes
`version_id` and `request_id`. Retain the request ID when retrying the same copy.
The selected published text version becomes one fresh workspace Artifact and
revision, with no source history, shares, or execution provenance. Strict
workspace audit records the source platform Artifact and version. Subsequent
source changes leave the copy independent. The source lock spans the local
resource and audit commit. A workspace-owned `artifacts.cleanup_copy` job
reserves deterministic object ownership before copying. After a five-minute
grace period, cleanup removes uncommitted destination and staging bytes.
Claimed or completed reservations cannot restart an incomplete copy; use a new
request ID. Failed cleanup jobs retain their ownership evidence.

## Provider File sources

`sharepoint_copy_to_files` imports original document, text, image, and video
bytes from a selected library, `outlook_mail_save_attachment` saves one
Outlook file attachment, and `google_drive_save_to_files` saves one Drive file,
exporting Google's own types to Office formats, all through
`services/integrations/files/create_copy.py`.
That shared operation owns the immutable File creation and storage services.
It uses workspace-private storage, a conversation link, and either an agent
revision actor with an optional named folder, or, for a person's **Save to
Files** click on a tool card, the person as revision actor and the Files
root. See [Microsoft Graph](integrations/microsoft-graph.md#view-and-save-attachments-from-the-message-card). The copy remains an ordinary workspace File
with the same access and retention rules. Download and category limits apply
before and during the transfer. For SharePoint, exact source size and any
supplied supported provider hash are checked before local effects. Outlook
reports no content hash, so Outlook saves rely on the declared and streamed
size limits. Google Drive returns no hash either; a Drive save checks the
size Drive reports for an uploaded file, the bounded MCP reply, and the
decoded bytes against a 20 MiB limit. Signed
provider URLs are never retained.

`reserve_file_revision` commits cleanup ownership in an isolated tenant
session without committing the tool's other work. The caller locks the
reservation before writing a create-only object through
`create_file_with_revision`. Storage writes settle before cancellation releases
the lock. The File, consumed reservation, and operation success audit commit
together. A failed transaction retains an unconsumed reservation for the
existing upload sweeper; failed deletion retains it for retry. A lost commit
response leaves a committed File and consumed reservation intact.

The SharePoint write tools resolve and read workspace File sources through
`services/integrations/files`, which keeps private File and storage access
behind the published integration boundary.
Approval retains its File ID, revision ID, and content hash. Execution checks
that the revision is still current and that stored bytes match it before any
provider request. Empty sources fail before storage access. The shared storage
reader checks metadata and bounds actual streamed bytes by the reviewed size
before verifying SHA-256. When an approver picks a different source File, the
card checks it automatically before approval. The server retains that
revision and rejects later source changes; it never selects a newer revision
during execution. Platform Files require a workspace copy first. The existing
document tools supply the editing step; failed SharePoint saves keep
the edited local revision. See the [document edit procedure](integrations/microsoft-graph.md#workspace-file-sources-and-copies).

`google_drive_create_file` uploads a workspace File of up to 20 MiB to the
person's Drive through the same seam. It runs without approval by default.
When an operator switches it to approval, the card pins the File's revision
and content hash, and execution refuses a File that changed after review.

