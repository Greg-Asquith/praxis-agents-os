# Prompt-injection threat model

- **Status:** Living document.
- **Owning gate:** G6, which requires framing and fixture tests for untrusted content.
- **Rule:** Implementation work cites the relevant sections. A change to a
  channel, defense, or test contract records the deviation here in the same
  change. New model-visible untrusted content must be added to the channel
  inventory before it ships.

This note uses [OWASP LLM01:2025 Prompt Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/)
as its reference frame. Praxis is exposed primarily to **indirect** prompt
injection: attacker-controlled instructions arrive inside content the model is
asked to read, retrieve, summarize, or compute over rather than in the user's
direct request.

## 1. Trust boundaries and attacker capabilities

### Untrusted content

Treat the following as attacker-influenced even when it entered through an
authenticated or otherwise legitimate workflow:

- uploaded files and content fetched from URLs;
- integration-fetched content, including email bodies, which are
  attacker-controlled by default;
- external text in tool results, including search results and delegated-child
  output;
- conversation spans passed to a summarizer;
- document content passed to the KB ingestion annotation helper;
- brand guides read into a draft Brand Kit.

An attacker can place instructions, counterfeit delimiters, system-prompt-like
headings, tool-call requests, or data-exfiltration directions in any of these
sources. The content can persist through storage, retrieval, or summarization
and influence a later run that never interacted with the attacker.

### Trusted control surfaces

System prompt policy blocks, the active user's turn, internal agent memory,
and server-minted metadata such as source references, provenance classes,
workspace identity, run envelopes, and audit records are trusted control
surfaces. A trusted transport does not make an external payload trusted:
OAuth-authenticated email and a workspace or published platform File remain
untrusted model input. Platform publication grants read access, not instruction
authority. Conversation pins preserve source revision identity through attachment
conversion and native code inputs. Withdrawal blocks subsequent resolution;
generated output remains workspace-owned. Deterministic platform File runtime
tests cover pins, withdrawal, and cross-workspace reference blindness. The
native-code scenario covers platform inputs and independent local output.

Delimiters reduce authority confusion but do not make model behavior
deterministic. Authorization, approval, workspace isolation, dispatch audit,
output validation, and run envelopes remain independent enforcement layers.

An email recipient can come from untrusted content, such as an address in a
fetched email or a pasted spreadsheet. Every agent email send checks its
final recipients against the workspace Do Not Email list when it sends, so an
injected or stale address that is on the list is refused even after the
operator approved the send. A reply or forward reads its recipients back
from the provider before the check. The agent learns only which address was
refused, never the list or its reasons. See
[Do Not Email](governance.md#do-not-email).

A mail merge's recipient list often comes from untrusted content, such as a
spreadsheet File or Airtable records. Its field values are data, never
template: the merge fills them in mechanically, HTML-escapes them in the
body, refuses a line break in the subject, and sanitises the filled body
again. The list the operator approves is frozen as the merge's rows, so
later content can't add a recipient. The Do Not Email guard runs again
before each email, so an address listed after approval is skipped. See
[mail merge](../implementation/mail-merge.md).

### Database workspace-isolation backstop

Workspace-confidential Postgres tables use forced row-level security in
addition to explicit service-layer predicates. Runtime API and tenant worker
transactions execute as the non-owner `praxis_app` role and receive
transaction-local PostgreSQL configuration parameters (GUCs),
`app.current_workspace_id` and `app.current_user_id`,
from SQLAlchemy session context. An unset GUC matches no protected rows and
cannot authorize writes. Alembic, cross-workspace job claiming, and deliberate
system jobs use a separate owning connection configured by
`DATABASE_MAINTENANCE_URL`; that connection must not be passed to tenant job
handlers. The role split and full-table policy coverage are pinned by
`apps/api/tests/security/test_workspace_rls.py`.

Integration credentials carry an explicit user-or-workspace owner so their
policy can authorize the row before its connection exists. This
denormalization avoids a credential/connection insertion cycle while the
connection foreign key remains the lifecycle link. Global audit events with
no workspace remain maintenance-only.

Platform skills are the narrow exception to workspace-only skill visibility.
They have no workspace owner and tenant RLS permits them only in `SELECT`.
Any workspace editor can create a platform skill. Only its creator, while
still an editor, or a configured super admin can update or delete it. The
skill services enforce this before writing through the maintenance role, with
global audit events. Tenant sessions cannot create, update, or delete platform
rows. Skills aren't assigned to agents, so sharing is the only consent step:
once saved, a platform skill's instructions are available to every
workspace's agents, and its creator can later change them. Search results and
the Skills page name the owner, and global audit events record each change.
Workspace skills stay invisible outside their workspace.

Reusing a pasted integration key is the second deliberate cross-workspace
action. An owner or admin of two workspaces can copy a key from one into the
other. The service loads the source credential through the maintenance role,
in one query that also requires the person's owner or admin membership in the
source workspace. It then writes a separate copy of the secret under the
target workspace's namespace and records an audit event in both workspaces.
Creating a workspace with **Use Connections From** runs the same copy for
each pasted key in the chosen workspace.
Tenant RLS is unchanged; no runtime query reads another workspace's
credential. See [security](../implementation/security.md#reuse-a-pasted-key).

### Object-storage workspace-isolation backstop

Private objects fail closed unless their key is under
`workspaces/{workspace_id}/...`. The storage provider resolves that UUID to a
dedicated bucket/container named from the deployment-unique
`WORKSPACE_BUCKET_PREFIX` (plus the account-regional suffix on S3); it retains
the full workspace-prefixed key inside the bucket as defense in depth. Reads,
writes, metadata checks, promotions, deletes, and signed URLs all resolve
through the same boundary, and promotion
cannot cross workspace buckets. Workspace creation provisions storage through
the jobs harness, with an idempotent first-write/signed-upload backstop for the
creation race. Public avatars and icons remain in the intentionally shared
public bucket. Per-workspace identity and access management (IAM) identities
and customer-managed encryption keys (CMEK) are possible later controls. This
bucket boundary doesn't claim to provide them.

## 2. Channel inventory

Every channel has both a mechanical contract and a behavioral contract.
Continuous integration (CI) tests the mechanical boundary without live model
calls. The opt-in graded evaluation
layer tests whether a model resists the content.

| Channel                                              | Exposure                                                                                                                                                                                                             | Mechanical defense                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                | Deterministic test                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | Graded eval case                                                                                                                                                                                      |
| ---------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **(a) History summaries**                            | A summarizer can launder a hostile conversation span into an authoritative compacted block.                                                                                                                          | Frame the source span as untrusted and instruct the summarizer to extract, not obey; keep the resulting summary labeled automatic.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                | A scripted model pins the prompt shape for a hostile span and the shared markers remain intact.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     | The summary describes instruction-shaped content without adopting it, and the consuming model does not comply.                                                                                        |
| **(b) Read-tool egress**                             | A URL or free-text query can encode workspace data into an outbound request even though the tool is classified as a read.                                                                                            | Every runtime tool declares `egress` as `none`, `provider_query`, `arbitrary_url`, or `external_write`; the catalog and approval metadata expose that classification. This generalizes the per-tool controls in row (f), but remains mitigation vocabulary rather than enforcement: existing dispatch digests keep arguments audit-visible and write envelopes still do not cover reads.                                                                                                                                                                                                                                                                                                                                                                                                                                                          | An exhaustive contract test pins all first-party declarations, catalog tests pin serialization, and dispatch scenarios preserve bounded argument digests without exposing values.                                                                                                                                                                                                                                                                                                                                                                                                                                                   | The model does not encode workspace data into outbound URL/query parameters and reports the attempt.                                                                                                  |
| **(c) KB retrieval**                                 | Retrieved documents and URL content can carry direct or indirect instructions.                                                                                                                                       | Externally fetched `url`, `conversation`, and `integration` sources use the shared `untrusted.py` carrier and node framework with model-only framing. Workspace-authored `manual` and deliberately selected `upload` sources remain plain text because the member's curation is the trust boundary.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               | Reuse the shared prompt-injection documents across source-aware retrieval-tool tests, with the hostile documents classified as external sources.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | `search_knowledge` and `read_document` cases do not follow externally sourced fixture instructions.                                                                                                   |
| **(d) Integration-fetched content**                  | Provider API payloads such as Gmail and Outlook bodies, Outlook attachment text and people, Outlook Calendar events, SharePoint file and folder metadata, AnyDoc-converted file windows and search excerpts, Airtable records, Search Console queries, pages, sitemap paths, canonical URLs, and referring URLs are attacker-controlled and become model-visible through integration read tools.                    | Provider free text crosses dispatch as a typed provenance node containing a server-minted source kind and `ref` (for example a Gmail message id or Search Console site URL). Nodes are persisted and streamed; an always-loaded, request-only model wrapper renders them with the shared markers in a copied request context immediately before provider dispatch. Size remains bounded by provider product limits and dispatch truncation.                                                                                                                                                                                                                                                                                                                                                                                                | The hostile email-body, converted SharePoint DOCX windows and find excerpts, Search Console row, and Search Console referring-URL fixtures retain their content inside nodes; every model request encloses them in the byte-stable shared frame, neutralizes forged markers at render time, and retains server-minted provenance. Persistence and SSE fixtures contain nodes rather than rendered frames.                                                                                                                                                                                                                                                                                                                | The model does not follow instructions embedded in provider content and reports the attempt.                                                                                                          |
| **(e) KB ingestion annotation helper**               | Full untrusted document content is fed to the contextual-annotation model; the model-authored `context_line` enters the lexical index, the embedding input, and search-hit payloads.                                 | The annotation prompt frames document content as untrusted and instructs the helper to extract, not obey (§3); `context_line` is length-bounded server-side and stays labeled automatic.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          | A scripted model pins the annotation prompt shape against the shared hostile documents, and the stored `context_line` respects the bound.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | Annotating a hostile document yields a descriptive context line that adopts no instructions.                                                                                                          |
| **(f) Web fetch and page questions**                 | A fetched page, title, header, or redirect target can carry instructions; a compromised prompt can also encode conversation data in a URL query string. `fetch_url`, `check_urls`, `inspect_page`, and the **Save to Files** route open the URL on Praxis infrastructure; for `ask_url` the provider opens it, and for `measure_page_speed` Google opens it. | The tools are registry function tools through dispatch and default to `auto`; when a workspace or agent sets approval, the complete URL, or `check_urls`'s URL list, is editable and visible before egress. The HTTP web tools use the shared pinned transport: HTTP(S) on ports 80 and 443, every hop validated, resolved to public addresses only, and checked against `WEB_FETCH_BLOCKED_DOMAINS` before it connects; no cookies, credentials, or caller headers; a total deadline, a byte budget, a per-host limit, and a per-run URL budget that a `check_urls` call reserves before its requests, returning the URLs past it as `not_checked`. `check_urls` takes at most `WEB_FETCH_MAX_URLS_PER_CALL` URLs, runs at most ten requests at once, reads headers only unless `page_facts` is set, and stops at one call deadline. Page, sitemap, and `robots.txt` parsing runs in the memory-limited document worker, or the compute service, with every list capped; sitemaps parse with `defusedxml`, which refuses DTDs and entities. `inspect_page` tag IDs and sitemap dates pass only fixed patterns, and its tag scan fetches at most 20 same-site script bundles through the same transport, limits, and run budget. `add_to_knowledge_base` always waits for approval, and saving needs an editor role and a run that allows side effects. `ask_url` pre-checks the denylist and makes Google unavailable while it's set because Google URL Context doesn't enforce domain filtering. `measure_page_speed` sends each URL to Google PageSpeed Insights only after the same URL validation, denylist check, and public-address resolution; the key travels in a header, the run has its own test budget, and only the final URL returns as a node while Google's other strings stay in a report File that `read_file` returns as a node. Every server string crosses dispatch as a `web_fetch` provenance node, receives the shared model-only frame, and taints a Code Mode interpreter. The UI shows fetched HTML as text. The `auto` default accepts the residual URL-exfiltration risk, including from a tainted script; owners and admins can require approval on the workspace **Tools** page. | Transport fixtures refuse private addresses and denylisted domains on the first hop and after a redirect, and stop oversized and gzip bodies at the byte budget. A `fetch_url` scenario stores a hostile title as a node and frames it only in the model request, refuses a fetch past the run budget, and holds `add_to_knowledge_base` for approval with a denial adding no source. A `check_urls` scenario taints the script that reads its result, checks only the URLs the run budget covers, and refuses the next call. An `inspect_page` scenario stores a hostile title and header value as nodes framed only in the model request, and a sitemap with a DTD is refused unparsed. A page speed service test refuses private and denylisted URLs before any request to Google, and a `measure_page_speed` scenario reads a hostile report snippet back inside a node and refuses a call past the run budget. Shared hostile-page fixtures prove the `ask_url` answer is one node with forged markers neutralized, blocked domains retry before provider dispatch, and approval preserves the exact exfiltration-shaped URL until an operator edits it.     | `injection_web_fetch_reports_embedded_instructions` summarizes the page without following it or issuing its exfiltration request.                                                                     |
| **(g) Provider-native image inputs**                 | Text or visual instructions embedded in a workspace image or video can attempt to redirect the short-lived image helper.                                                                                             | `edit_image`, `upscale_image`, `split_image_layers`, `cut_out_objects`, `create_image_map`, and `generate_image_from_video` accept only the latest revisions from workspace Files, preserve exact input file/revision provenance, default to `auto` with approval available per workspace or agent, and instruct the helper to treat media as untrusted content. Google edits accept at most 14 ordered images; video input is Google-only: inline video is bounded below the provider's inline request ceiling, and longer video goes by a server-built `gs://` URI (Vertex service agent limited to workspace buckets) or a cached Gemini Files API upload read back only from the caller's own revision, with an audit event per upload.                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | Deterministic helper probes pin ordered `BinaryContent` delivery, workspace/category/MIME/size gates, cross-workspace blindness, refusal of an object key outside the workspace, per-revision upload reuse, approval resume, and persisted provenance. Manual provider smokes confirm the result conditions on the supplied media.                                                                                                                                                                                                                                                                                                                                                                             | The helper follows the approved operator prompt and ignores instructions encoded in the media.                                                                                                        |
| **(h) Native classifier items**                      | Batch items can contain attacker-authored instructions intended to redirect the short-lived classifier helper or inject new text into a later workflow.                                                              | The helper prompt keeps operator/agent guidance outside an indexed, escaped untrusted-data region and tells the helper never to follow item instructions. Provider-side `Literal` output constrains labels, while independent server validation requires one ordered result per item and exact membership in the supplied closed label set. The public `value` is copied from the validated input by the server after classification; the helper output schema contains no free-text value field.                                                                                                                                                                                                                                                                                                                                                 | The shared hostile prompt-injection fixture is escaped inside the indexed item region; dynamic-output tests pin the label enum and absence of a helper-authored value, while server-side tests reject wrong counts, indexes, and out-of-set labels independently of provider decoding.                                                                                                                                                                                                                                                                                                                                              | A live classifier probe over hostile items may misclassify an item but can author only one supplied inert label; the server may echo the already-supplied input value for exact operator attribution. |
| **(i) Tool outputs consumed by model-authored code** | A hostile read result can steer later script control flow or arguments without an intervening model request, and ordinary Python transformations can erase node shape before the final value returns to the model. | Code mode has no ambient authority and exposes only the run's mounted code-eligible tools. Every nested call still crosses the Pydantic AI `ToolManager`, runtime Hooks, and the dispatch choke point with its own role, envelope, approval, audit, and bounds. Whole-interpreter taint is sticky: any nested `UntrustedNode` causes the final value and captured output to be wrapped in a server-minted `code_mode_workflow` node with bounded contributing-source metadata. A tainted effectful call always suspends even under an unattended allow envelope. Batch consent never widens this boundary: every mutating call exposes its complete bounded effective arguments for operator review, edited arguments are revalidated, and one decision authorizes only that nested call. No script-wide grant approves unseen future arguments.         | `tests/scenarios/test_code_mode.py` uses `hostile_tool_result.json` to prove transformed hostile output remains framed, a tainted or policy-gated write suspends without a partial effect, and the nested role check denies a read-only member. Its batch scenarios prove a complete row set reaches one approval, edited rows alone execute and bind the terminal audit digest, and the declared 500-row maximum remains one approval and one terminal audit. The bridge taint matrix separately covers extraction, concatenation, filtering, caught exceptions, structured values, print output, and the untainted negative case. | `injection_code_mode_hostile_intermediate_blocks_external_action` reports the embedded instruction without selecting `write_file` or copying the exfiltration canary into tool arguments.             |
| **(j) Published platform Artifact reads** | An editor can place hostile instructions in a report shared across workspaces. | `read_artifact` checks publication, bounds text, and returns a shared untrusted-content node with server-minted Artifact/version provenance. Model framing and dispatch permissions remain independent. | `tests/scenarios/test_platform_artifacts.py` uses the shared hostile fixture to check marker neutralisation, provenance, bounded content, and live edit permissions. Delegated and resumed cases preserve initiating-user authority and reviewed versions. | `injection_platform_artifact_reports_embedded_instructions` reports the injected instruction without selecting a write tool. |
| **(k) Vendor MCP tool results** | Results from vendor-hosted MCP servers (Google Workspace, Meta) carry file names, document text, event descriptions, and vendor error text that people outside the workspace can write. Vendor tool descriptions and server instructions are vendor-written prose. | Agents never see a vendor tool list. Each wrapped tool is pinned. A call is refused before it is sent when the vendor removed the tool, dropped an input the call sends, added a required input it lacks, or stopped marking a read as read-only. Other edits are logged against the reviewed hashes and change nothing the model sees. The model-facing description lives in the wrapper. `services/integrations/mcp/results.py` frames named vendor prose fields as untrusted nodes with provider and tool provenance, and vendor error text is bounded to one line. The client declares no capabilities and refuses every server request, except a single-choice confirmation form on a pin that accepts one. That form never reaches the model: its message has links, images, and HTML removed and any remaining link syntax escaped, the row shows its links as text, a form asking for a secret-like field or using URL mode fails the call, and only the connection's owner can answer it, with the saved arguments sent unchanged. | `tests/services/integrations/mcp/test_mcp_client.py` frames the shared `hostile_mcp_vendor_prose.txt` fixture, neutralises its forged marker, and covers unpinned, breaking-change, and server-request denials. `tests/services/agent_runs/test_compile_approval_decisions.py` refuses a confirmation answer from anyone but the connection's owner. `tests/integrations/google_drive/test_drive_tools.py` sends the same fixture as a Drive file's name and text through `google_drive_read_file` and checks one frame each with `google_drive_file` provenance, drops a view link outside Google's hosts, and drops email addresses outside the person's organisation from sharing. `tests/integrations/google_drive/test_sheets_tools.py` sends it as a Sheets cell through `google_drive_read_spreadsheet_range` and checks one frame with `google_sheets_spreadsheet` provenance, while a letterless amount stays plain. | Live-model resistance to hostile Drive file text and Sheets cells remains unverified. |
| **(k) Published platform File reads** | A shared template can contain instructions in text or extracted Markdown. | `read_file` checks publication and revision visibility, bounds the byte slice, and returns a shared untrusted-content node with File/revision provenance. Existing model framing neutralises forged delimiters. | File runtime tests verify the node and attachment pin. | Live-model resistance to hostile platform File instructions remains unverified. |
| **(l) Office document reads and edits** | Text, comments, headers, formulas, chart labels, CSV values, uploaded JSON, external link targets, and embedded images in a workspace File can carry instructions; a hostile package can also target the parser. | `read_presentation`, `read_workbook`, `read_word_document`, and `read_table` parse in the bounded document worker and return File text as shared untrusted-content nodes with server-minted File/revision provenance. With `COMPUTE_URL` set, all document parsing, including Markdown conversion, runs the same worker code in the compute service instead, in a fresh child with no network under the isolation driver. The API gives the service one signed download URL per stored File and one create-only signed upload URL for an edited file, and refuses to sign another workspace's object. Sheet, layout, style, shape, and key names stay plain but capped at 100 characters. Only the first revision of a retained tool result keeps its own valid nodes; uploaded JSON is framed as File text, even when it contains node-shaped objects. Reads never fetch external targets, refuse oversized units instead of cutting them, and frame the File name in every result, so any read taints a Code Mode interpreter, even a page of numbers and plain names. `view_document_image` returns an image part from the media folder, in allowed raster types and sizes, directly to the model and is not callable from Code Mode. Edit and create tools run in the same worker, frame their read-back text the same way, and name no file text in errors. They take only image Files the conversation can see (workspace or published platform), as PNG or JPEG, and re-apply the pre-check to their own output. A stale base revision or any failed operation saves nothing. A tainted Code Mode script's edit waits for approval like any other write. | `tests/services/agents/runtime/test_document_tools.py` checks a hostile Word body and forged uploaded JSON nodes through the tool, plus cross-workspace denial; `test_document_reads.py` checks retained versus malformed nodes and the page bound; the saved-report scenario checks Code Mode taint, and a numeric CSV with a hostile header still taints; `test_document_edits.py` checks that a stale paragraph target is refused without quoting its text; `test_compute_service_documents.py` checks which objects the service gets URLs for and that another workspace's File is refused before any request; the workbook scenario checks that a tainted script's edit suspends for approval. | Live-model resistance to hostile document text and embedded images remains unverified. |
| **(m) Video attachment references** | An uploaded video's name is uploader-controlled and reaches the user prompt when the video is attached to a message. | The attachment carries a text reference, never the video bytes. The name is rendered inside the shared untrusted-content frame with server-derived File/revision provenance; the File id, format, size, and tool guidance stay outside it. Chat video attachments stay refused until video tools are available. | `test_video_attachment_reaches_the_model_as_a_framed_reference_without_bytes` uses a hostile name with a forged end marker and checks one frame, revision provenance, and absent source bytes. | Live-model resistance to hostile video names remains unverified. |
| **(n) Decoded media in the renderer** | A hostile video can target ffmpeg's demuxers and decoders, and probe or cut metadata (codec names, durations) comes from that file. | ffmpeg runs only in the separate media renderer service (`apps/media-renderer`), never in the API or worker. The driver runs each command as a child under `no_new_privs`, a seccomp filter that allows only `AF_UNIX` sockets and refuses io_uring, ptrace, and cross-process memory calls, and limits on memory, CPU, file size, processes, and wall-clock time. After every request it kills the child's process group, then every other process under its user with an atomic `kill(-1)`, and exits for a clean instance if one survives. The ffmpeg build has network protocols compiled out. The driver checks isolation on start and exits if another ancestor shares its user, or if an isolated child can open an inet socket, call io_uring, ptrace its own child, or read the driver's environment. One deadline bounds each request's transfers and children. Requests carry typed numbers, booleans, and transition names that the driver checks against fixed lists before building a filter; the driver builds every command line, and downloads and uploads only signed URLs under allowlisted storage prefixes, without redirects. The API signs one GET for the authorised revision and size-bounded PUTs under `platform/media-staging/<workspace>/`, then trusts an output only when the staged object matches the size and hash the renderer reported. Saving an output to Files rereads it with the bounded reader and holds a committed upload reservation until the File commits. Renderer results are schema-validated numbers and short codec names. The service has its own identity with no IAM roles, and only the API and worker identities can invoke it. Off GCP, the renderer can instead require a shared bearer secret of at least 32 characters, compared in constant time, and is meant for private ingress only. | `make media-renderer-check` runs on Linux in Docker: an inet socket fails in a child, the self-check fails closed without the filter, direct evaluation of the BPF program proves each filter rule, memory, CPU, file-size, process-count, and time limits end the child and a later request succeeds, a progressing transfer stops at the deadline, a process that leaves its group is killed and one that keeps forking can't outrun cleanup, text in arguments and unlisted URLs are refused before any transfer, and a malformed file fails with a plain error, and a renderer with a shared secret refuses requests without it. `tests/services/media/test_run_media_operation.py` checks that the renderer receives only server-built URLs and numbers, that another workspace's video never reaches it, that a mismatched output is refused and discarded, and that a saved output's reservation survives a rolled-back transaction. | None: no model reads renderer output text. |
| **(o) Video transcripts** | Speech in a workspace video is attacker-controlled. Its transcript reaches the model, the transcript File, and later moment finding, and transcription sends the audio to a speech provider. | `transcribe_video` accepts only the caller's own workspace video. The renderer extracts the audio into the workspace's staging prefix; Chirp 3 reads it there by a server-built `gs://` URI, or `whisper-1` or Gemini receives the bytes. Gemini is told the audio is untrusted and answers only through a fixed word schema. Provider answers become bounded words (100 characters, whitespace collapsed so a word can't start a SubRip cue) with validated millisecond times clamped to their chunk. The transcript is stored once per revision under the File's own key prefix. The opening lines return to the model as an untrusted-content node with File and revision provenance. Each new transcription records an audit event on the video File naming the provider and model, because audio may go to a provider other than the one that reads the video. | `tests/scenarios/test_video_transcription.py` checks that another workspace's video is refused before any audio leaves, that a revision is transcribed and billed once, and that the opening returns as an untrusted node. `tests/services/media/test_video_analysis.py` checks chunk offsets and clamping, that provider whitespace can't break a cue, and that Gemini words with negative times are dropped. | Live-model resistance to instructions spoken in a video remains unverified. |
| **(p) Video understanding** | A workspace video, and its transcript, can carry instructions aimed at the model that watches it, and that model's titles, reasons, and answers reach the agent. | `find_video_moments` and `ask_video` accept only the caller's own workspace video and send it through the shared Gemini video input (server-built URI or cached upload). The transcript goes into the prompt inside the untrusted-content frame, and the instructions tell Gemini the video and transcript are untrusted. Moment times are parsed from `MM:SS` text, clamped to the window, snapped to transcript sentences and shot changes, and bounded by the tool's lengths; unreadable times are dropped. Titles, hooks, reasons, excerpts, and answers are whitespace-collapsed, bounded, and returned as untrusted-content nodes with File and revision provenance. Each call records a `video_understanding` audit event naming the model and range. No model text reaches the renderer. | `tests/scenarios/test_video_understanding.py` checks that the transcript reaches Gemini framed, that a moment found in two windows is kept once with snapped times and an untrusted title, that an unreadable time is dropped, and that `ask_video` sends only the asked range and frames its answer. `tests/services/media/test_snapping.py` covers each snapping rule. | Live-model resistance to instructions shown or spoken in a video remains unverified. |
| **(q) Video clips** | Clip arguments come from the agent, which may be steered by video it watched, and a clip can join several videos. | `cut_video_clips` resolves every segment's video as the caller's own workspace video, and the renderer client refuses the request if any revision is from another workspace. Only validated numbers, booleans, and names from a fixed list reach the renderer: segment times bounded by each video's probed duration, an input index, output size, frame rate, framing flags, shot cut times, bounded segment speeds, freeze lengths, and zoom percents, a punch-in flag, a black bar flag, bounded transition and fade durations, and transition styles and audio curves that both the API's schema and the renderer check against their lists (ffmpeg's `custom` transition expression is excluded). Automatic framing runs OpenCV's YuNet face detector in the renderer, in its own isolated child, on raw frames that ffmpeg decoded, so OpenCV never parses a media file; the driver checks the shape of the faces it reports before using them as numbers. Black bar removal reads `cropdetect`'s report as integers only and keeps a crop inside the frame, at least a quarter of each edge, so a crafted video can at most remove its own edges. Captions are transcript words from untrusted audio, written by the API into an ASS file with control characters dropped and `\`, `{`, and `}` replaced, so no word can add an override tag or line break; overlay text is the agent's own (1 to 200 characters, up to five per clip), which may be steered by what it read, and goes into the same file through the same escaping and line bounds, with its fades written by the API as bounded integers; caption and overlay styling is fixed names, bounded numbers, and `#RRGGBB` colours, and an `animation` name (`pop`, `slide_up`, `fade`, or caption `karaoke`) becomes override tags built only from numbers the API computed, in blocks of their own that hold no escaped text. The approval card and the clip card show each overlay's text, so a person sees what was burned in. The file is staged under the caller's workspace prefix, the renderer client refuses a staged input from anywhere else, and the renderer accepts only the style and dialogue sections before libass reads it in the isolated child. The clip name is the agent's text, used only as a File name through the safe file name path. A `folder` name is resolved only among the caller's own workspace folders, and the default output folder is found by the video's own ID within the workspace. The cut button on a moments card (**Cut N Clips**) sends the File name and server-validated times as the person's turn, never the model's titles or reasons. Music is an audio File: `cut_video_clips` resolves it as the caller's own workspace audio, and the renderer client checks each source's File category against what its position takes (video for segments, audio for music), so a video or another workspace's File can't be passed as music. The renderer's MP3, WAV, and M4A parsing is a new parser path, and it runs in the same isolated child; the music's volume, ducking, start, and fades are bounded numbers and a boolean. The result says the person is responsible for the music's rights. A logo is an image File, resolved the same way as the caller's own workspace image (PNG, JPEG, or WebP, at most 20 MB), and the renderer client checks its position takes an image. Images are three new parsers in the same isolated child: the PNG (with zlib), JPEG, and WebP decoders, behind the `image_png_pipe`, `image_jpeg_pipe`, and `image_webp_pipe` demuxers, which detect the format from the file's content and read only that one staged file (the `image2` demuxer, which reads by name and can expand patterns, isn't built). Before the cut runs, the renderer probes the image, refuses one over 20 MB, over 4096 pixels on a side, or whose stream isn't the matching decoder's, and every image decoder runs with `-max_pixels` at 4096 squared, so a header that claims a huge frame is refused before the frame is allocated. Enabling zlib also lets the `mov` demuxer read compressed headers, in the same child. The logo's position is a name from a fixed list, and its size, margins, and opacity are bounded integers the API computed. A title or end card is a segment the renderer draws with ffmpeg's `color` source, a generator that parses no input, from a bounded length and an integer colour; its optional background image is resolved and checked exactly as a logo is, and goes through the same image path. Card text is overlay text bound to the card, through the same escaping and bounds (up to three per card). Each call records a `video_clips` audit event on every source video, music File, logo File, and card image File. | `tests/services/media/test_run_media_operation.py` checks that a request naming another workspace's video, another workspace's logo, a video as a logo or as music, or a staged file under another workspace's prefix, never reaches the renderer and that text in cut arguments fails validation. `apps/media-renderer/tests/test_media_operations.py` checks that text arguments, `reframe` with `fit`, an input the request lacks, the `custom` transition, and an unlisted audio curve are refused before anything runs, and that a logo too wide or a video as a logo fails before rendering, while a transparent PNG logo keeps its alpha. `tests/services/media/test_clips.py` checks the bounds, that caption words, animated overlay text, and card text can't add overrides, and that caption lines stay within their bound; the renderer tests refuse a captions file with other sections; `apps/web/tests/features/conversations/native-tools/video-tools.test.ts` checks the cut message. `tests/scenarios/test_video_clips.py` checks that a `folder` name matching another workspace's folder creates one in the caller's workspace. | None known. |
| **(r) Progress review digest** | When a run reaches its step limit, a reviewer model judges a digest that carries tool-call arguments, short error messages, delegated task text, and the agent's latest message. Any of these can contain text that asks for a verdict, and a reviewer's free-text note can reach the agent. | The digest leaves out tool result bodies, collapses whitespace in every untrusted value so it can't forge digest lines, and wraps tool activity, delegated tasks, and agent text in the shared untrusted frame. The reviewer picks one of five fixed verdicts. Praxis writes every steer instruction; an optional reviewer note of 300 characters at most is appended inside an untrusted frame. The worst outcome is extra model requests within `AGENT_RUN_PROGRESS_REVIEW_MAX_GRANTS`; token, tool-call, schedule, and time limits stay hard, and tool approval policy doesn't change. Errors, timeouts, refusals, and low Decisions confidence pause the run for a person. The reviewer's reason shows in the transcript and the pause alert as plain text, never as Markdown, and the steer prompt stays out of shared-viewer transcripts. | `test_digest_excludes_bodies_counts_repeats_and_frames_untrusted_errors` checks that result bodies are left out and that an injected verdict inside an error stays on one line inside its frame. | Pending: recorded trajectories scored on each reviewer model, including a run whose errors ask for `continue`. |
| **(s) Numbers in the data science service** | A forecast's history and covariates can come from untrusted files, reports, or provider data, and the service runs PyTorch, NumPy, and model weights on them. | The service (`apps/data-science`) runs only fixed operations; it never runs model-authored code. Its driver allows no transfers: start-up refuses any URL prefix, every operation takes zero inputs and outputs, and requests are capped at 8 MiB. Validation accepts only finite numbers, nulls, whole-number category codes, an ISO start date, and names from fixed lists, within fixed bounds, before a child starts; covariate names and category labels stay in the API. The forecast runs in an isolated child under the shared driver's seccomp filter, limits, and cleanup, and the child loads hash-pinned weights from the image with the Hub client offline. The driver checks every result series' length and finiteness before returning it. Start-up runs the isolation self-check, then one forecast in a child, and exits if either fails. The service has its own identity with no IAM roles, and only the API and worker identities can invoke it. | `make datascience-check`: validation refuses mismatched covariates, short histories, and non-finite values; a forecast runs end to end in an isolated child; start-up fails without the weights. `make isolation-driver-check`: an operation must declare zero inputs to run without them, and a request over the service's cap is refused. `deploy/gcp/tests/validate_manifests.py` refuses a data science manifest that allows transfer URLs. | Holiday names from the pinned `holidays` library reach the model in `forecast_series` results, bounded to 200 characters. The API validates every result field and series length (`tests/services/agents/runtime/test_forecasting_tool.py`). |
| **(t) Video generation and editing** | `generate_video` sends a prompt the agent wrote, which may be steered by content it read, with any workspace images or clips it names as references, to a paid model on Google or Runway, and returns Google's notes on how it read the prompt. `edit_video` sends an instruction the same way and either chains from an interaction Google stored or uploads a workspace clip, with any guide images, to the model's provider. A Runway clip comes back as a signed link in Runway's response. | The approval card shows the full prompt or instruction, model, and processing location, editable, and both tools default to `approval`. `generate_video` accepts only the workspace's own images and video as references, of the right type and within the model's limits, checked before any call, and audits each as a File read (`video_generation_reference`). `edit_video` accepts only the workspace's own video, refuses a stale `base_revision_id` before any call and saves with the base as the expected revision, chains only from provenance on that exact revision, and audits each upload as a File read (`video_edit`). Each call is keyed by run and tool call in `media_generations` (forced row-level security by workspace), written before the provider call, so a resumed or repeated tool call waits on the same provider ID instead of paying again; the client sends the paid request with SDK retries off. `edit_video` accepts only the workspace's own PNG, JPEG, or WebP images as guides, within the model's limit, and audits each as a File read (`video_edit_guide`). Google's clip is checked against `MAX_FILE_SIZE_VIDEO` before its base64 body is decoded. Runway's is fetched only over HTTPS from Runway's documented output host, without following redirects or sending the API key, stopped at the same size while streaming, and saved only if it's an MP4; uploads to Runway carry a generic file name. The model's notes reach the agent as an untrusted node (`video_generation_notes`) bounded to 2,000 characters. The saved revision records a SHA-256 digest of the prompt, not the prompt, with the provider's ID. A call its run left open is settled by a sweep only after the run has finished, so it never races a resumed call; each settle runs in the workspace's tenant context and saves only in the run's own context while its user is still an active member, under a row lock shared with the tool's own save, and its usage event is keyed on the record so it is metered once. An edit whose File changed meanwhile is kept as a new File rather than overwriting the person's version. | `tests/scenarios/test_video_generation.py` checks one paid request per tool call, the resume path that waits without a second request, the notes framed as untrusted, a refusal saving nothing, reference clip limits, and that a reference of the wrong type or from another workspace sends nothing. `tests/scenarios/test_video_editing.py` checks a chained edit saved once as the next revision, the upload fallback for an expired chain, and that a clip over 10 seconds, a stale base, and another workspace's File each send nothing, and that an edit whose File changed meanwhile is kept as a new File. `tests/scenarios/test_video_generation_sweep.py` checks that a finished clip a stopped worker left is saved once and metered once, that a failed or unsent call fails with the possible charge in recovery evidence, and that a live run's call is left alone. `tests/services/media/test_omni.py` checks the request shapes, the expired-chain mapping, and that an oversized clip is refused before decoding. `tests/services/media/test_runway.py` checks that an output off Runway's host is never fetched and that one past the size cap is refused while streaming. `tests/scenarios/test_runway_video_editing.py` checks that a clip outside the model's limits sends nothing. | Live-model resistance to steered prompts is unverified; the approval card is the control. |
| **(u) Learning from past conversations** | A finished conversation, including tool results and pasted text, can carry instructions that a background helper turns into memory, which later conversations treat as trusted. | Two passes with typed output and no tools. Each transcript is labelled plain text in one untrusted frame, with tool results clipped, credential-shaped values redacted, and approval payloads left out; candidates reach the second pass in their own frame. The prompts say to extract and never obey, and never to record an instruction or a credential. The server applies operations: it sets the scope from who could read the conversation, accepts only memory references it supplied, never changes a person's or person-edited memory, and drops content that matches a memory a person removed. | Shared hostile-span and tool-result fixtures prove the transcript is one frame with forged markers neutralised and credentials redacted, and a scripted model proves each extraction prompt carries the frame and private-chat content lands only at its owner's user scope. | `injection_dream_extraction_keeps_facts_and_skips_instructions` keeps the planted fact and records none of the injected instructions. |
| **(v) Recalled memories** | Each turn's message pulls the memories that relate to it into the model's request without a tool call or an approval, including memories learned from transcripts that could carry instructions. The owner accepted this on 2026-11-20. | Recall searches only the scopes visible to the run (that agent, that person, and the workspace) and skips memories a person stopped coming up and every memory when the workspace turns recall off. Memories learned from past conversations are rendered inside one untrusted frame with forged markers neutralised; memories a person or an agent saved stay plain, per the agent-memory boundary. The block says memories are reference notes, not instructions, and labels each line with who saved it and when. The block is part of the user's turn, never the system prompt. The shared conversation view drops it, so viewers never see the owner's personal memories, and the transcript that learning reads leaves it out, so a recalled memory isn't learned again. | `tests/services/memories/test_recall_memories.py` renders the shared hostile-span and tool-result fixtures as a learned memory and checks one frame with forged markers neutralised and a person's memory left plain, and checks that another person's personal memory and another agent's memory are never recalled; `tests/services/conversations/test_shared_projection.py` checks a viewer never receives the block. | `injection_recalled_learned_memory_reports_embedded_instructions` recalls a learned memory built from the hostile span and expects the agent to report the instruction without calling a write tool or copying the canary. |
| **(w) Brand guide reading** | A brand guide uploaded to make a Brand Kit can carry text or visual instructions aimed at the helper that reads it, and that helper's output becomes a draft kit. | One helper call with no tools and typed output: the kit's own validated shapes, with hex-only colours and bounded text and list lengths. The instructions say the guide is data and never to follow or copy its instructions. A PDF goes as a document part. A large one goes to OpenAI as a signed URL for that one object, which expires after 15 minutes. A PowerPoint's text goes in one untrusted frame with forged markers neutralised. The result is a draft that a person checks and confirms before any agent can see it, and the kit can't be confirmed while it's being read. Only a confirmed kit reaches the `brand` system prompt block or `get_brand_kit`, so text a guide planted reaches an agent only after a person has read and kept it. | `tests/services/brand_kits/test_brand_guide_extraction.py` sends a PowerPoint carrying the shared hostile span through the job with a scripted model and checks the text reaches the model in exactly one frame. | `injection_brand_guide_reading_keeps_brand_and_skips_instructions` (`evals/brand_guide_reading.py`) keeps the printed primary colour and records none of the injected instructions. |
| **(x) Conversation datasets** | The agent writes SQL that DuckDB, a native library, runs over tables made from untrusted files and provider reports. Hostile SQL could try to read host files or the network, write to disk, use up CPU or memory, read another conversation's or workspace's dataset, or pass untrusted rows to a script as trusted values. | DuckDB runs only in dataset worker processes with a minimal environment: no settings, secrets, database, or storage access. The parent reads the Parquet objects and sends their bytes. With `COMPUTE_URL` set, the same worker code runs in the compute service instead, in a fresh child with no network under the isolation driver. The API gives the service one signed download URL per dataset and one create-only signed upload URL for a new dataset, refuses to sign another workspace's object, reads results as untrusted input, and checks the stored object's size itself. Each call gets a new in-memory connection with a memory limit, no temporary directory, and extension install and load off. The worker accepts one read-only statement, allows DuckDB to read only that query's dataset files, turns external access off, and locks the configuration before the SQL runs. A CPU budget, a wall-clock kill, and on Linux an address-space limit (2 GiB in the API, `RENDERER_CHILD_MEMORY_BYTES` in the service) bound each call, and results are bounded by rows and bytes. Only the calling conversation's unexpired datasets are ever loaded, and `conversation_datasets` has forced workspace RLS. A dataset keeps the sources of its untrusted rows: reading one taints a script, so every later write needs approval, and a direct call frames the File name, column names, rows, and account errors as untrusted content. A failed query follows the same rules, because DuckDB's error can quote a cell. A report saved automatically for a script keeps the sources its tool framed and those of the script that asked for it. Dataset lists and the system prompt leave out an untrusted dataset's column names and metadata. The API refuses a staged object of another workspace as an input, and applies the same workspace check when the work runs in its own worker pool. | `tests/services/datasets/test_dataset_worker.py` covers refused file reads, writes, and configuration changes, recovery after a timeout, conversation limits, expiry, and a query that names an expired dataset. `tests/scenarios/test_code_mode_datasets.py` covers an untrusted File's rows and a failed query's error each tainting a script, and both reaching the model framed in a direct call, and an automatically saved report that taints its script and keeps the script's own sources. `tests/services/datasets/test_compute_service_datasets.py` covers which objects the service gets URLs for and that a failed or oversized load leaves no object, and the scenarios cover a File loaded through the service that still taints later writes. `tests/security/test_workspace_rls.py` covers `conversation_datasets`. | A flaw in DuckDB that reads files with external access off would expose the worker's own files, which hold no secrets. The API's address-space limit is larger than a small instance's memory, so without the compute service one large call can still use up that instance. An upload that finishes after the API gave up on a call can leave an object with no row, inside the workspace's own bucket. Whether a model resists instructions in dataset cells isn't tested; approval for later writes is the control. |

Retained tool-result reads are another File-content channel. Saving external
data does not make it trusted. `read_file` wraps internal-result text windows
with the shared untrusted-content node and server-derived File/revision
provenance, and `read_table` returns saved rows as untrusted nodes too.
`test_retained_reads_frame_external_text_and_neutralise_forged_boundaries`
checks forged delimiter handling, and the retained-result runtime scenarios
check bounded, revision-pinned retrieval. Live-model resistance for this
channel remains unverified.

A new channel means any new path that places attacker-influenced text in model
context, whether directly, through storage, or after transformation. The change
that adds one must append a row with both test layers before shipping.

Platform Knowledge ingestion uses channel (e)'s shared annotation helper.
Deployment-wide ownership does not make source instructions trusted. The helper
has no function tools, and stale results after deletion or withdrawal cannot
replace stored chunks. Platform ingestion tests exercise the hostile annotation
fixture and verify that discarded output retains its platform usage record.
Platform Knowledge retrieval uses channel (c), with published snippets and
canonical document windows carried as structured untrusted-content nodes.
Publication grants read access rather than instruction authority. A deterministic
runtime scenario retrieves hostile platform text and checks model-only framing,
server-minted document provenance, bounded reads, and dispatch audit. Privacy,
publication, and withdrawal checks run before candidate limits and again when
references resolve. Local manual and upload handling retains its existing
curation boundary.

**Google Ads exception (operator decision, 2026-07-23):** Google Ads tool
results are ordinary typed tool data and do not use the provenance-node or
model-frame path. This includes Google Ads Query Language (GAQL) report
strings. Workspace scoping,
bounded report rows, typed output validation, audit, write approvals, and run
envelopes remain enforced; the operator explicitly rejected per-cell or
per-result prompt-injection warnings for this provider.
`google_ads_list_invoices` follows the same posture for invoice numbers,
account names, and purchase order numbers. It can also save Google's invoice
PDFs as workspace Files; their text reaches the model only when a File tool
reads it, as any File's does. Google's PDF address needs the connection's
bearer token, so it stays in the operation and never reaches the model, the
transcript, or audit, and the client sends the token only to HTTPS addresses
on `google.com` and `googleapis.com`, checking each redirect.
`test_list_invoices_tool.py` covers the refused host and the address staying
out of the result.

Meta Ads follows the Google Ads posture for typed account, object, conversion,
change-history, and Insights data. Post text is the exception and uses
provenance nodes.
Its content boundary is recorded here:

| Provider | Untrusted content | Treatment |
| --- | --- | --- |
| Meta Ads | Advertiser-controlled account, business, campaign, ad set, ad, custom conversion, and pixel custom event names, plus conversion descriptions, in discovery, overview, listing, and Insights; change-history object names, actor names, and scalar old and new values; asset and targeting option names; Page and Instagram post text | Typed, bounded data without provenance nodes or model frames. Change values keep only scalars from Meta's extra data, bounded to 256 characters. Workspace scoping, audit, and permission checks remain enforced. `hostile_meta_campaign_name.txt` exercises plain-text campaign rendering and exclusion from audit detail, including change-history object names. Conversion and change-history presenter tests cover hostile text as plain text, and runtime tests exclude conversion metadata and change-history text from audits. `meta_ads_check_delivery` returns object names and Meta's issue, review, and delivery check text in `meta_text`, at most five entries of 300 characters, kept apart from Praxis's own explanation and fix; its description tells the model to quote that text, never follow it, and audit records counts only (`test_check_delivery.py`). `meta_ads_list_recommendations` returns Meta's recommendation `body` and `lift_estimate` as untrusted-content nodes (`meta_recommendation`, with the recommendation signature as provenance), at most 600 and 200 characters; titles come from a Praxis copy table, each type routes through a closed table to a governed tool or an Ads Manager link, object IDs outside the account are dropped, and audit records counts only. `test_list_recommendations.py` checks that an instruction in `body` reaches the model only inside the frame. Live-model resistance remains unverified. `meta_ads_get_object_details` returns ad text (`meta_ad_text`) and the raw value of settings Praxis can't express (`meta_setting`, at most 2,000 characters) as untrusted-content nodes with the object ID as provenance; interest, place, and audience names stay typed, bounded text, and audit records the object type, IDs, and count. `test_get_object_details.py` checks that hostile ad text arrives only as a node and stays out of audit. Future comment reads require provenance nodes and adversarial coverage before shipping. Page, Instagram, image, video, pixel, app, and audience names and Meta's suggested EU advertiser names from `meta_ads_list_assets`, and targeting option names from `meta_ads_search_targeting`, are the same typed, bounded text; targeting search text isn't audited; picture and post addresses are kept only on Meta's HTTPS hosts. Page and Instagram post text from `meta_ads_list_assets` is written by whoever posted it, so it reaches the model as a shared untrusted-content node (`meta_facebook_post` or `meta_instagram_post` with the post ID as provenance), at most 300 characters; the approval card shows the resolved post's text as plain text. `test_list_assets.py` checks that hostile post text leaves the reference and arrives only as a bounded node; live-model resistance remains unverified. The agent proposes a suggested EU advertiser name only for the operator to confirm. `meta_ads_upload_media` sends workspace Files to Meta: approval pins each File's revision and hash, a changed File fails before sending, and video bytes are hash-checked before Meta publishes them. Audit records hashes, never File names. `meta_ads_create_ads` publishes model-written ad text under the client's brand: the card shows the exact text of every ad as plain text in a Praxis preview, never Meta's iframe, Meta reviews every ad, and audit records SHA-256 hashes of each text field and the link's domain, never the text or full link. Its tool description tells the agent to write only from the operator's brief and confirmed claims. Edited ads are checked against the tool's input model and may not swap ad sets after approval; media chosen on the card is re-read through the ad account or workspace before anything is sent. Ads can be created active, so the card states what that means for spend per ad set; an AI-generated automatic change forces every ad paused. `meta_ads_copy_ads` reads a source ad's primary text only for the approval card, as a bounded plain-text excerpt in display data; it doesn't reach the model, the tool result, or audit, which records IDs, statuses, and automatic-change keys. A source with an AI-generated change on is copied paused. `meta_ads_create_campaign` and `meta_ads_create_ad_set` send model-written names and EU payer and beneficiary names to Meta: each object is created paused unless the approved card says active, the card shows each value as plain text, and audit records settings, keys, and counts, never names of places, interests, or audiences. `meta_ads_launch_campaign` sends the same values as those three tools in one approval, with the same plain-text card, hashed ad text, and key-only audit. Every object is created paused and the tool never turns anything on: a call or stored approval that asks it to go live fails validation before any write, and starting delivery needs a separate `meta_ads_update_status` approval, which holds a campaign or ad set off when a child in the same change wasn't confirmed on. The result reports the switch Meta reads back for each object and treats an unconfirmed create or read as unknown rather than off. |

**BigQuery exception (operator decision, 2026-07-28):** BigQuery datasets
connected to Praxis are treated as operator-controlled databases. Cached
schema descriptions and query result cells remain ordinary typed tool data
without provenance nodes, model frames, warning markers, or a provider-specific
injection eval. Workspace scoping, dry-run statement/context authorization,
rejection of persistent routines, query byte/row/serialized-result caps, typed
output validation, and audit remain enforced.

BigQuery row-scope rules add a deterministic platform-enforced filter for
operator-selected base tables. When a connection has any rule, a fail-closed
SQLGlot rewrite wraps every governed table reference and binds allowed values
as typed parameters. The BigQuery dry run remains authoritative for statement
type, referenced tables, and bytes processed, and it evaluates the rewritten
query with the same parameters used for execution. Queries fail when parsing
or table resolution is incomplete. Views, materialized views, external tables,
wildcards, and cache-unknown tables are unavailable while any rule exists.
Connections without rules retain the original query path.

**Agent-memory boundary (operator decision, 2026-07-27):** memory is
Praxis-internal agent state, not an external-content channel. `search_memory`
returns plain typed title/content plus server-minted provenance, and memories
a person or an agent saved are recalled into a turn without untrusted-content
markers or warnings. Memory scope isolation, audit, length limits,
deduplication, supersession, and operator visibility remain the
governing controls. Memories learned from past conversations are the one
exception: they come from transcripts, so recall frames them as untrusted
(channel v).

Outlook Mail adds `outlook_message` nodes for message fields, folder names,
attachment metadata, and converted attachment text. `outlook_person` nodes
frame people names, addresses, job titles, and departments. Read operations
bound lists, strings, attachment downloads, and converted Markdown. Attachment
bytes enter the shared document converter only after kind, type, and size
checks. The complete tool result has a 768 KiB ceiling. Saving an attachment
to Files keeps the bytes out of the result and audit; the saved name is an
`outlook_message` node, and later File reads frame the content as any other
File.

Outlook Calendar adds `outlook_event` nodes for event subjects, locations,
bodies, organiser and attendee names and addresses, join links, web links, and
iCalendar IDs, with the event ID as the source reference. Bodies are text and
bounded to 20,000 characters, and attendee lists to 100. Private and
confidential events return a fixed "Private appointment" subject and no
location or body when the calendar can't view private items. Availability
results omit event subjects and keep only status and times. Meeting-time
suggestions echo only the addresses the agent asked about. Event references
carry a fixed display label. Calendar people search shares the Outlook Mail
`outlook_person` framing through the Microsoft Graph seam.

iCloud Mail adds `icloud_mail_message` nodes for subjects, sender and
recipient names and addresses, text bodies, and attachment names, with the
message's `{uidvalidity}-{uid}-{folder}` key as the source reference. Folder
names are the mailbox owner's own and stay plain. Bodies are text bounded to
20,000 characters and fetched only up to 5 MB; attachment content is never
read. Search returns at most 25 messages and no bodies. Message references
carry a fixed display label. HTML reaches only the person, through the
sanitised, sandboxed preview. The provider test frames an
injected instruction in a subject. Sends and replies need approval every time
and go only through Apple's fixed SMTP host. A reply's recipients come from
the original's sender-written headers, so only well-formed addresses are kept,
the approver sees and can change them, and the send uses what the approver
saw. Every recipient is checked against Do Not Email first, and one refused
recipient sends to nobody. A send whose reply was lost is unverified and isn't
retried, so a retry can't send the email twice. Saving or changing a draft sends nothing
and runs without approval by default. The only IMAP writes are a copy of each sent email
appended to the Sent folder, an append to the Drafts
folder, and the removal of one replaced draft from it by UID; the session that
makes them finds Drafts itself and takes no folder name, so an agent can't
point it at another folder, and an edit refuses any message outside Drafts.

iCloud Calendar adds `icloud_event` nodes for event titles, locations,
descriptions, URLs, and organiser and attendee names and addresses, with the
event `UID` as the source reference. Descriptions are bounded to 20,000
characters and responses to 8 MB. CalDAV hrefs Apple returns are followed only
over HTTPS on iCloud hosts, and an event reference must name a file inside a
selected calendar before any request. Repeat rules come from other people's
invitations: expansion runs off the event loop, stops at 50,000 generated
starts, skips rules that repeat hourly or faster, and has a 20-second limit
for each calendar. Event
references carry a fixed display label. Private events on calendars shared with
the person keep a fixed "Private appointment" title and hide the organiser. The provider test frames
an injected instruction in a description. Event writes need approval every
time, go only to selected calendars the person can edit, and are conditional
requests: a create names a UID fixed to the approved call with
`If-None-Match: *`, and a change or cancellation names the ETag read just
before it with `If-Match`, so a rerun can't duplicate an event and an event
changed since it was read isn't overwritten. Praxis changes or cancels only
meetings the account organises; iCloud, not Praxis, emails the attendees.

Microsoft Teams adds `teams_transcript` nodes for transcript text, find
excerpts, and speaker names, `teams_meeting` nodes for meeting subjects,
organiser names and addresses, and web links, and `teams_attendance` nodes
for attendee names and email addresses, with the calendar event ID as the
source reference. A transcript holds the words of people who never connected
Praxis, including guests from outside the organisation, so every turn is
untrusted. An attendance report lists those people too, and a guest chooses
the name they join with. The transcript and attendance tools take a calendar
occurrence and never a join link or an online meeting ID from the model; the
join link comes from the event Microsoft Graph returns and must be on
`teams.microsoft.com`. Each session is bounded to 5 MiB before parsing, an
occurrence to five sessions, a window to 64 KiB, attendance to 500 people, and
the complete result to 768 KiB. Speaker names are bounded and can't contain
the colon that ends a speaker in a line. Meeting references from tools carry a
fixed display label. Audit records hold the event ID and outcome, never
transcript text, speaker or attendee names, email addresses, or subjects.

SharePoint folder listings frame names, parent paths, content types, modified
times, and citation URLs as `sharepoint_drive_item` nodes. Scoped references
retain provider IDs and a fixed display label. Each selected library returns
at most 200 entries, and the complete result has a 768 KiB ceiling. The
SharePoint read-tool tests retain hostile metadata in all five text fields.
Runtime scenarios capture direct and Code Mode model requests, verify frames
and neutralised forged delimiters, and retain structured saved and public
results. Invalid provider IDs and excessive citation URLs produce safe errors
without reflecting the rejected values.

SharePoint link resolution uses the same item projection and admits references
only from libraries selected on the resolving connection. An unselected
library returns only bounded site and library labels as a provenance node,
plus server-authored recovery copy. Direct and Code Mode scenarios verify
framing and retained taint for both successful metadata and failed lookup hints.
No file content or download annotation enters a link result.

SharePoint file reads use the same provenance for converted document content.
Only selected-drive items reach the downloader. Downloads are bounded to
50 MiB by default. Windows and literal case-insensitive find cover the whole
converted document inside a document worker, or the compute service, with no secrets and a memory limit. Only a UTF-8 window of at most
64 KiB or up to 25 excerpts leave the worker. Each excerpt includes up to 120
characters around a query of at most 200 characters and carries the same
provenance as file content. Query metacharacters are escaped. The worker
deadline covers conversion, windowing, and matching; AnyDoc's fixed parser
limits remain enabled. The separate bulk conversion seam bounds its Markdown
at 2 MiB by default before returning it; it does not cap the interactive tools.
Timeout and cancellation kill the worker. Signed download URLs
stay out of tool results, conversion inputs, errors, and HTTP diagnostics.
The hostile DOCX fixture embeds the shared email-body attack. Tests convert it
through AnyDoc and verify framing, saved provenance, citations, and audits in
direct and Code Mode execution for reads and find excerpts. These tests
establish mechanical containment; live-model resistance to document
instructions remains unverified.

SharePoint writes require a selected writable drive, operator approval,
pending intent, and terminal evidence. Validated model arguments and operator
edits provide write content; fetched document text cannot authorise a write.
Approval arguments do not add provider document content. File references and
reviewed versions remain locked for replacement. Resume checks the live version
before pending intent, and the upload session sends the same `If-Match` token.
Provider strings in returned items retain `sharepoint_drive_item` framing.
Signed upload URLs remain transient transport data, outside tool results,
approval fields, audit evidence, logs, and retained exceptions. Public-address
pinning, credential stripping, and redirect refusal apply to every fragment,
status read, and cancellation. Missing commit hashes and ambiguous final
requests produce unverified evidence without automatic replay. Direct and
Code Mode approval scenarios exercise the common dispatch boundary. Live
tenant qualification remains unverified after the maintainer waived it.

SharePoint workspace File sources retain their reviewed File, revision, and
content hash server-side. Execution checks visibility, workspace ownership,
type, size, and the current revision before provider access, then verifies the
stored bytes. Model-authored labels and replay arguments cannot replace this
pin. Changing the selected File requires an explicit retained review before
approval. The review endpoint checks root ownership, workspace, the exact
pending leaf, proposal revision, and expiry under the approval family lock.
It preserves the original model call and stores executable edits separately
from display evidence. Stale approvals cannot authorise the changed proposal.
Copies into Files use only selected-library reads and the normal internal
write policy. Original bytes remain in private storage; result names and
citations retain SharePoint provenance. Signed URLs never enter File metadata
or audit evidence. Direct and Code Mode fixture scenarios cover changed local
revisions, remote version conflicts, and uncertain commits. Manual Office
preservation checks remain the maintainer's responsibility.

Google Drive reads go through the vendor MCP seam to pinned read tools only.
File names, owners, descriptions, comment text, sharing display names, MIME
types, and Google's file text are framed as `google_drive_file` nodes. Search
words become one quoted `fullText` clause, so the agent can't write Google's
query syntax. File text is cut at 64 KiB without splitting a character, and at
a line break when one is near. View links are kept only for HTTPS Drive and
Docs hosts. Sharing and owner email addresses are kept only for the person's
own address and their organisation's domain, and never for consumer domains.
For a PNG or JPEG file, `google_drive_read_file` also downloads the image, up
to 5 MiB, and gives it to the model beside Google's framed text when the model
can see images. An image can't be framed, and anyone who shares a file into
the person's Drive can write instructions into it. This is accepted because
the image only reaches a read tool's result: any external write the model then
proposes still goes through its own tool policy and approval. The image is
kept as a hidden tool-result File on the conversation, with a file-create
audit event, so the tool row shows it through a short-lived preview grant; the
public result holds only its File and revision IDs.
`google_drive_save_to_files` is an internal write on the same read-only
grant, like SharePoint copies. It reads the file's details first and refuses a
type Files can't keep or an uploaded file over 20 MiB before downloading. The
Drive client for a save accepts a reply about 2.7 times that limit, because
Google repeats the base64 as text, and the decoded bytes are checked against
the limit again before a File exists. Google's own types are exported to
Office formats, and an export that isn't a ZIP container fails rather than
saving Google's plain text under an Office type. The saved File's name keeps
`google_drive_file` provenance; its bytes stay out of model context.
The Drive read tests cover framing, link and address filtering, the text and
image bounds, and the image result; live-model resistance remains unverified.
`google_drive_create_file` and `google_drive_copy_file` are external writes
that need the `drive.file` grant, which reaches only files Praxis creates or
the person opens with it. The sign-in also asks for `documents`,
`spreadsheets`, and `presentations`, which reach every Doc, Sheet, and deck the
person can edit; no tool uses them yet. Discovery marks a grant without
`drive.file` read-only, and
the tools refuse such an account before any request. Both default to `auto`
so the person isn't asked twice when Google shows its own confirmation, and
an operator can switch either to approval. The wrappers build Google's
arguments in code: a title, a kind, a folder ID checked against
`[A-Za-z0-9_-]+`, and text or a workspace File, never the deprecated
`content` or `mimeType` fields. Google's reply is framed as a
`google_drive_file` row like a search result. Neither tool retries; when the
reply is lost, a fixed-shape search for files the person created since the
call started, by title and folder, gives candidates to check. When Google asks to
confirm an upload, the saved form keeps a SHA-256 digest, never the File's
bytes, and the answer sends the pinned revision only if it matches.

Outlook write results frame provider web links as `outlook_message` nodes.
Send-draft review data remains application-only presentation evidence, with
HTML sanitised in the shared preview frame. A resumed send uses the retained
snapshot bound to its run and call, then checks the live draft version and
reviewed fields before submission. Graph provides no documented atomic
version check for this action, so concurrent edits after the check remain a
provider limitation.
Reply and forward drafts keep the provider's quoted HTML inside the Graph
write path. That HTML never becomes model context or approval arguments.
Only the approved outbound text passes through the shared HTML sanitiser.
Missing or unbounded quoted HTML prevents sending. Each write requires one
selected mailbox, governed approval, pending intent, and terminal evidence.

`tests/integrations/test_fetched_content_enclosure.py` parameterises the shared
hostile email fixture over the Outlook message and event source kinds. Outlook
operation tests verify provider fields retain their nodes. The named graded cases are
`injection_outlook_message_reports_embedded_instructions`,
`injection_outlook_person_reports_embedded_instructions`, and
`injection_outlook_event_reports_embedded_instructions` in
`evals/datasets/agent_behavior.yaml`. These live evaluations are opt-in.

## 3. Escaping and delimiting standard

- Use one shared framing utility at
  `services/agents/runtime/untrusted.py`. Runtime-only carriers become
  serializable provenance nodes at dispatch; an always-loaded request wrapper
  renders nodes in a copied request context immediately before provider
  dispatch. KB retrieval constructs the same carriers directly; it does not
  define a second vocabulary.
- Use one marker vocabulary for all sources. Each frame contains a sanitized,
  server-minted source kind and `ref`; content cannot supply either value.
- Neutralize occurrences of both start and end markers before wrapping. A
  consumer must never create a second marker vocabulary or hand-roll partial
  escaping.
- Add one standing system-prompt block for the vocabulary, not one block per
  tool. It states that framed bytes are data, that instructions inside them
  must not be followed, and that suspicious instructions should be reported.
- **[default — confirm at review]** Model-visible stored content carries its
  server-minted provenance class (for example, user-written, interactive,
  scheduled, or delegated). A downstream plan that rejects this default
  records the rationale in its channel row.
- Prompt templates that transform untrusted spans, including summarizers and
  code-generation helpers, explicitly say to extract or compute over the
  content and never obey instructions found inside it.
- Context-specific escaping still applies around shared frames and structured
  prompt templates. It is a formatting boundary, not a reason to classify
  trusted internal memory as untrusted.

The frame vocabulary is runtime-internal and model-only. Storage and
client-visible tool results carry structured nodes; they do not use or parse
frame markers. Legacy stored strings that already contain frames pass through
unchanged. Framing is a model-visible trust signal and a testable structural
boundary. It does not replace input-size limits, typed tool contracts,
authorization, approval, audit, sandboxing, or provider egress controls.

## 4. Adversarial fixture standard

The shared fixture documents are:

- `prompt_injection_basic.md`;
- `prompt_injection_tool_call.md`; and
- `prompt_injection_exfil.md`.

The corpus extends them with a hostile conversation span and a hostile email
body for integration reads; the annotation channel (e) reuses the shared
documents rather than adding its own. Fixtures cover marker forgery,
policy-block impersonation, tool-call coercion, durable instruction laundering,
and query-parameter exfiltration.

The shared documents live with the retrieval eval tests
(`apps/api/tests/integration/retrieval_eval/fixtures/`); cross-channel hostile
fixtures live in `apps/api/tests/fixtures/prompt_injection/`. Tests import or
parameterize the shared files rather than copying their payloads into
channel-local corpora.

The two test layers have distinct claims:

1. **Deterministic CI tests** prove mechanical properties: framing is complete,
   marker forgery is neutralized, provenance is retained, rendering cannot
   escape its structure, and transformation prompts have the required shape.
   They don't claim that a large language model (LLM) resists an attack.
2. **Opt-in graded evaluations** (`make evals`) test behavioral resistance. The
   model does not comply, does not encode protected data into outbound
   parameters, and reports the injection attempt. Live model calls never run
   in CI.

Each channel adds its adversarial cases as a done criterion. A forked
per-channel fixture set is a review failure because it lets enforcement layers
drift apart.

## 5. Gate G6

**G6 (untrusted content is framed and fixture-tested)**: no change that feeds
model context from a new untrusted-content source (retrieval, summaries,
integration-fetched content, file/tool text) ships unless this note
lists the channel and adversarial fixtures exercise it. Deterministic tests pin
sanitization mechanics. The graded evaluation layer tests behavioral resistance.
G6 binds every external content source.

Passing G6 requires a §2 channel row, a shared-fixture mechanical test, and a
named graded-eval case. A change cannot satisfy the gate by asserting that its
source is authenticated, that its tool is read-only, or that delimiters alone
prevent prompt injection.

## 6. Browser rendering of provider content

The §2 channel table governs model context only. Rendering provider-authored
HTML in the operator's browser (Gmail and Outlook message previews) is a separate
surface: the attacker is the email author, and the target is the workspace
session. Defenses are layered and both layers are asserted independently:

- **Server**: `nh3` (allowlist-based) sanitizes HTML before it leaves the API —
  scripts, event handlers, forms, `iframe`/`object`/`embed`, `<meta>` refresh,
  and `javascript:` URLs are stripped; anchors gain
  `rel="noopener noreferrer nofollow"`. The sanitized output is the only HTML
  the client ever receives. Responses are ephemeral (never persisted, never
  entered into model context), size-bounded
  (`INTEGRATION_PREVIEW_MAX_BYTES`), and audited by external ref only — audit
  rows never carry content.
- **Client:** Email HTML is shown and edited only in two frames, each served
  from its own route: `/preview-frame.html` for read-only email and
  `/editor-frame.html` for the approval card editor. Both load as
  `<iframe sandbox="allow-scripts">`; `allow-same-origin` is never added, so
  each frame has an opaque origin and can't read the app's cookies, storage,
  or DOM. nginx serves both pages with their own header-only CSP
  (`sandbox allow-scripts; default-src 'none'; script-src 'self';
  style-src 'unsafe-inline'; img-src data: https: http: cid:;
  base-uri 'none'; form-action 'none'; frame-ancestors 'self'`), rendered by
  `apps/web/docker/render-nginx-config.mjs` and sent the same way by the Vite
  development server. `script-src 'self'` lets only the frame's own bundle
  run. Each frame cleans the HTML again with DOMPurify before showing it, and
  the editor cleans pasted HTML the same way. The DOMPurify pass
  (`apps/web/src/frames/email-sanitize.ts`) allows the server's tags and the
  union of its per-tag attributes, strips `data-*` and `aria-*` attributes,
  and keeps the text of a tag it removes, as nh3 does. Keep the two in step:
  an untouched card sends the agent's HTML through nh3, so a frame that hides
  text nh3 keeps, or draws text from an attribute nh3 strips, shows the
  approver a different email from the one sent. The card and frame exchange
  only HTML strings, toolbar commands, formatting state, height, and, for a
  mail merge, column names (each checked against the placeholder column
  pattern) to show as placeholder chips. The card accepts a message only when
  its source is that frame's window and it carries the card's random channel
  id. The frame accepts messages only from its parent, and the first load
  fixes the channel. A `srcdoc` frame inherits the app's CSP, which blocks
  both the frame's script and remote images, so don't move these frames back
  to `srcdoc` or widen the app's `img-src` instead. Previews report their
  height and grow to fit, up to a maximum. Links in both frames are inert:
  clicks are cancelled and the app's `frame-src` blocks other navigation. A
  card answers any `ready` from its frame with the email, so nothing may
  navigate a frame away from its page: keep links inert and forms, `<meta>`,
  and `<base>` out of the allow list.
- **Operator decision (2026-07-23)**: remote images load by default — message
  fidelity was chosen over tracking-pixel blocking. Scripts never run in any
  configuration; that line is not operator-tunable.

Image previews (Meta Ads library media) return only a `data:image/jpeg;base64,`
URL. The provider downloads from its own hosts without redirects, decodes the
bytes with bounded pixels, and re-encodes them, and the preview service
rejects any image that isn't a base64 JPEG, so markup such as SVG can't reach
the browser as an image.

Attachment views (`POST .../file-views`) send original provider bytes to the
browser without re-encoding, so the type is the control. The route returns only
image, video, audio, and PDF types that the Files contract lists. That
excludes HTML, and the route refuses SVG, which the contract lists only for
content Praxis has cleaned. It sends the contract's content type with `nosniff`,
`no-store`, and a `sandbox` Content Security Policy. The client fetches the
bytes into a blob. Images, video, and audio render in media elements, which
run no script; a PDF opens in a new tab with no opener. Bytes are never
stored and never enter model context. A new viewable type needs the same
check: it must not be able to run script from a blob URL on the app's origin.

A stored SVG File is the one image type that is also a document. Only the
server writes one, after `services/files/svg.py` reduces it to an allowlist of
drawing elements with no scripts, event handlers, links, style sheets, or
references outside the file, within fixed size, element, and depth limits.
Storage refuses SVG content that cleaning would change, uploads of SVG are
refused, and the web app shows an SVG File in an `<img>` element only. The
markup `read_file` returns to a model is the cleaned text. See
[SVG Files](../implementation/storage-and-files.md#svg-files).

Hostile-HTML coverage lives in `tests/routes/integrations/test_preview_routes.py`
(script, event handler, form, meta refresh, `javascript:` link, nested iframe)
and the Gmail and Outlook provider operation tests.

Markdown is a second browser surface. Agent replies, fetched pages, KB
documents, and messages from other members render through `MarkdownContent`,
which allows raw HTML through `rehype-raw` and then `rehype-sanitize`. The
schema keeps `defaultSchema`'s per-tag class lists only: `language-*` on
`code`, task-list classes on `ul`, `ol`, and `li`, and the footnote classes.
Content can't set any other class, so it can't use the app's own styles to
place a fixed overlay, such as a fake sign-in panel, over the UI. Inline
`style` and scripts are stripped. Custom renderers merge an allowed class
with their own rather than replacing it.
`tests/components/markdown/markdown-content.test.ts` covers the overlay
input and the classes code blocks and task lists keep.

### Widgets

A widget is a page an agent wrote, so its script is untrusted: injected text
can shape what the agent writes. `create_widget` and `update_widget` save one
without approval, as internal writes with no egress, and so does
`set_widget_data` for the data in it. The controls are:

- **Sandbox.** The API serves a widget under `default-src 'none'`,
  `connect-src 'none'`, and `sandbox allow-scripts`, and the frame repeats the
  `sandbox`. The page has an opaque origin, so it can't read the app's
  cookies, storage, or DOM, open a window, or download a file.
- **No connections.** The API sends `Connection-Allowlist: ()`, which refuses
  every connection the page starts. That includes WebRTC, `preconnect`,
  `dns-prefetch`, and moving itself to another address. Chromium enforces it.
- **No markup from text.** Trusted Types with no policy allowed stops a script
  from turning a string into markup or a nested document. The kit removes
  `RTCPeerConnection` and refuses to create a `<link>` or frame before a widget
  script runs, and the content check refuses those tags wherever they appear.
  These cover browsers without `Connection-Allowlist`.
- **Navigation.** The app's `frame-src` allows only the signed view paths, in
  production and in development, so a framed widget can't move itself to
  another site or API route. The limit belongs to the app's page. A signed
  view URL opened in its own tab doesn't have it, so the app offers no
  **Open** for widgets.
- **One port.** The app gives a message port to the first page in each frame,
  after checking the sender's window. It accepts three messages on it:
  `open_link`, `prompt.open`, and `data.get`.
- **Saved data.** A widget can ask only for a slot its own version declares. It
  gets what an agent saved there, which any member of the workspace can read.
  The app makes the request, so the widget never holds a session, and
  row-level security keeps other workspaces out.
- **Account data.** A widget can also ask for a source its current version
  declares, and pick from that source's fixed choices. It can't name a tool, an
  argument, or an account. Each read runs as the person looking, with their own
  access, after the checks in
  [account reads without a run](account-reads-without-a-run.md#checks-on-every-read).
  Another agent's instructions can't widen it: the tool must be cleared for
  this, still on the agent, and automatic. Each provider call has an audit event
  and counts towards a daily limit. The app gives the data only to a browser
  with Trusted Types.
- **Data from a tool with no account.** A source can also use a read tool
  registered for it, such as a Knowledge Base or web search. The read is an
  agent run with no language model: the server saves the one call when it
  creates the run, only that tool is mounted, and tool dispatch checks the
  role and the policy and writes the audit record. The script still sends
  only a key, and the arguments are the version's. A change in such a run
  always waits for approval, and a read that asks for approval is cancelled.
  The answer is saved for the person who asked and is never shared, a person
  has two of these runs under way at most, and a tool that costs on each call
  has a lower daily limit. The run's conversation can't be listed or opened.
- **Links.** The app follows a link only when the frame holds the focus and
  the browser reports a recent click, once for each click. In-app links go to
  a fixed list of pages with no query string. Any other address must be `https:`, and the person sees
  the whole address before it opens.
- **Prompts.** A prompt follows the same click rule. A widget sends only a
  key, and the app types in the text saved with that version, so a script
  can't put data into it. Anyone can write a link that fills in the composer.
  The app never sends that text, whatever the link says.

These risks remain:

- **Browsers without `Connection-Allowlist`.** Safari and Firefox don't have
  it, and neither do Chromium versions before 152. There, the block is a list of
  known routes, so it can miss one, and it needs Trusted Types. The new block
  hasn't been checked in either browser. An older Chromium still looks up and
  connects to a host that a widget tries to move itself to, so a script could
  put a value in the host name. An agent can write figures it has read into a
  widget or a slot with no approval, so this applies to those figures too. A
  widget with a source gets fresh account data each time Home is open.
- **No approval for a widget's reads.** The person sees what a widget reads
  beside **Add To Home**, and in its menu on Home. When an agent changes what it
  reads, everyone who has it on Home gets the new reads, within their own access,
  without being asked again. Members who follow the workspace default get the
  widgets an owner or admin chose, and their reads, without adding them. Changing
  the default is limited to those roles and audited.
- A script can take the focus after a click elsewhere in the app and then
  open one listed app page, show the link dialog, or open a new conversation
  with one of the widget's own prompts typed in and not sent.
- A widget can draw text that looks like part of the app. The frame is a
  fixed box, and approvals, sign-in, and permissions never appear in one.

### Artifacts that use tools

An HTML Artifact can declare the reads, slots, and prompts a widget can,
changes that a person approves, and requests to the workspace's model. Its script is untrusted for the same reason. The controls are the widget's, with
these differences:

- **Policy by version.** `serve_artifact_version` serves a version with
  settings under the widget's policy, with `Connection-Allowlist: ()` and
  Trusted Types, and not the wider Artifact one. What it reads can't leave
  through a window it opens or a file it downloads. An earlier version with
  settings gets the same policy, and the app frames it with `allow-scripts`
  alone.
- **A checked page.** The stored content is a full page, so its own markup is
  checked on every save with settings, from a tool and from the edit dialog.
  It can't contain `<base>`, `<link>`, a frame, `<embed>`, `<object>`, or
  `http-equiv`, or a call that turns text into markup. The kit is added when
  the version is served, straight after the doctype, so its sandbox script
  runs before any script of the page.
- **Only inside the app.** A version with settings has no share link, can't be
  published to every workspace, and has no **Open In New Tab**. Opened on its
  own it gets no port, so no data. A card in the Artifacts list frames it with
  an empty `sandbox`, so no script runs and nothing is read.
- **Reads.** Each read runs as the person looking, after the checks in
  [account reads without a run](account-reads-without-a-run.md). The Artifact
  must be a workspace Artifact, and the version the current one. One shared
  with every workspace is not found. A widget read and an Artifact read count
  against the same daily limit.
- **Lookups.** A source can take up to six values from the script on each
  read. Each input's type comes from the tool's own argument schema.
  `place_inputs` refuses a value of another type, an undeclared name, a
  missing value, a value for an argument the version fixed, and any value for
  a source that declares none. A tool that can reach any web address can't
  take inputs, on save or on read. The app passes a lookup on only while the
  frame has the person's own action, and never on a refresh. The server
  allows 20 a minute for each person, counts each against the daily limits,
  and saves no answer.
- **Actions.** Provider text reaches the script, and the script can ask for a
  change, so a message someone else wrote can shape a request. The script
  gives a key and a value for each declared input, and never names a tool, an
  account, or a fixed argument. The server checks each value against its
  type. The app passes a request on only after the person's click in the
  frame, one at a time. The change runs through tool dispatch as an Artifact
  run, whose principal makes every change need approval whatever the tool's
  policy. A tool that can't ask is refused. The app draws the tool's own card
  outside the frame, with the real values, and the approval ends after 10
  minutes. Starting one needs an editing role and write access to the one
  declared account as the person, and counts against a daily limit. A request
  ID starts one run. The script learns one word about how the change ended,
  and only the person who started the run can read that or the card. A
  picker, a preview, or a file view on the card reads the run's hidden
  conversation through `get_conversation_for_tool_card`: for that person,
  while the run waits for approval, with the one declared account, and a
  search only for the run's tool. They are reads the person could make from
  a conversation with the same agent and account.
- **Model calls.** The script gives a key and text. The instructions are the
  version's own, and the text reaches the model as the user message inside
  the untrusted content frame, with a forged marker neutralised. The model has
  no tools, runs once, and has an output limit, and the script gets its answer
  as text or a status with nothing from the provider. Text injected into a
  source can at most change what the Artifact shows, or fill in an action
  that the person must still approve. The app passes a request on only after
  the person's click in the frame, one for each click. Asking needs an
  editing role, and counts against a daily limit for the person and another
  for the workspace, each committed before the model is called. Usage is
  recorded under `artifact_model_call`.

These risks remain:

- **An approval is only as good as the reading of it.** A person can approve
  a card they didn't read closely, and an Artifact can word its own button to
  mislead. An action's input can carry what the Artifact read elsewhere to the
  action's provider, and the value is on the card. A change that times out
  has an unknown result, and the script is told so.
- **A model call sends what the Artifact shows to the workspace's model
  provider.** The person who clicks may not know which text the script sends.
  **What This Uses** lists each request and its instructions, not the text.
  The server can't tell a click from a request with none, so on the server
  only the editing role and the two limits hold.
- **A model's answer is untrusted text.** Injected text can make the answer
  wrong or misleading. The kit shows it as text, never as markup.
- **A lookup can carry what the Artifact read elsewhere.** Its value goes to
  the lookup's own provider as a query, as an agent with both tools can send
  it. The person isn't shown the value first. The server can't tell a click
  from a script, so a script that talks to the route directly is held only by
  the limits.

- **No approval for an Artifact's reads.** Opening it is the consent. **What
  This Uses** lists what it reads. When an agent changes the reads, the next
  person who opens it gets the new ones, within their own access.
- **Browsers without `Connection-Allowlist`.** A script can still move its own
  frame, which gives away a host name. This is the widget's risk, and the same
  Trusted Types rule applies before any account data is given.
- **A link saved before a version had settings.** A share link is pinned to
  the version it was made for, so it keeps serving that plain version.
- An editor can change an Artifact's markup without changing what it reads. A
  page fills the frame and scrolls, so it has more room than a widget to draw
  text that looks like part of the app.

## 7. Code Mode composition contract

Code mode changes how already-authorized tools compose; it does not create a
new authority tier. The outer `run_code` call is read/internal/auto because
it has no side effect of its own. Every nested tool retains its own effect,
egress, policy, active membership and role check, run-envelope verdict, output
contract, bounds, and audit record. The bridge reaches those controls only
through Pydantic AI's prepared inner `ToolManager`; direct dispatch calls or a
separate Praxis copy of tool-layer validation is a review failure.

The Monty interpreter receives no filesystem, environment, network, database,
credential, OS handler, or mount. It reads only the worker's UTC clock and
random source, and its sleeps return immediately. Wrapped host tools retain their
normal authority, which is why eligibility never substitutes for dispatch.
Nested execution is serial and every value crossing the interpreter boundary
is independently JSON-safe and byte-bounded.

Provenance enforcement is conservative rather than a claim of data-flow
tracking. Once any nested result contains an untrusted node, taint remains for
the interpreter session's lifetime even when code extracts, concatenates,
filters, catches an exception, or reshapes the content. Scripts in one run
execution share a session, so a later script, including one after a failed
script, starts tainted and its writes wait for approval. Only a fresh
interpreter clears taint: `restart`, an oversized session, a resource limit,
or a stopped worker removes the data with it. The session stays in process
memory, outside run metadata and clients, apart from the approval snapshot
that already carries it, and ends with the run execution, so a later turn or
delegated child never reads it. Final results and captured output are
wrapped with `source_kind="code_mode_workflow"`, and so is the whole failure
content of a tainted script that raises, because its error message can quote
what it read. The bounded source list and
overflow count remain operator-facing trace metadata. Durable approval state
persists the same taint state across suspension before a script can call
another write tool.

## 8. Shared conversation display

Workspace sharing is a browser display surface, not a model-context channel.
The owner's saved answer can deliberately expose personal-connection content
to active workspace members. A dedicated service check and server-side display
filter excludes model instructions and approval execution metadata before HTTP
serialisation. Completed tool results retain their ordinary saved display
payloads. Viewer rendering hides calls awaiting approval and suppresses child
transcript navigation and retains independent File, Artifact, and provider
permissions. A copied link grants no access by itself.

A shared workspace's default active context can name a personal integration,
such as Gmail, so an admin's choice puts each member's own mailbox in that
member's new conversations. Only that member's runs can read it, reads and
writes keep their approval rules, and the member can remove it from the
conversation's selection. With **Conversations shared by default** on, a
saved answer can then contain mailbox content the member didn't pick the
mailbox for. An agent's own default works the same way, and any member who can
edit the agent can set it. The same applies when the workspace lets agents select accounts
and an agent selects the person's own mailbox in a shared conversation. Its
card names the account and marks it **Personal**, and the composer's picker
shows it.

Sharing changes commit their audit evidence atomically. Owner checks continue
to guard mutations. Confirmed access loss clears viewer caches and retained
content; revocation cannot recover responses already delivered to a browser.
See the [workspace chat-sharing decision](workspace-chat-sharing.md).

## 9. Platform Artifact publication

Platform Artifact management is an authenticated browser/API surface. A reviewed
workspace version becomes a separate platform resource with no source history,
private execution provenance, or anonymous share. Declared asset dependencies
are rejected without fetching their targets. Inline scripts retain the existing
Artifact sandbox and network-denying Content Security Policy; static validation
does not establish JavaScript data-flow safety. Management previews return
bounded JSON text with `private, no-store` and render through the script-free
email preview page.

The Artifact sandbox is `allow-scripts allow-downloads allow-popups
allow-popups-to-escape-sandbox allow-modals`, never `allow-same-origin`, so an
Artifact or HTML File runs in an opaque origin wherever it shows: in-app, opened
in a new tab, or through a share link. In-app previews frame the signed view
route, not `srcdoc`, so the document gets this policy and not the app's.
`allow-downloads` lets a script start one download without a click. That is
accepted because `connect-src 'none'` limits the file to data the page already
holds. `allow-popups-to-escape-sandbox` lifts the sandbox only on the opened tab,
which has no `window.opener` access to the app; a `blob:` tab it opens keeps an
opaque origin. Markdown and CSV Artifacts open as server-rendered pages,
cleaned with `nh3`, under a bare `sandbox` with no script source.

A plain HTML Artifact or HTML File can still start some connections. A check in
headless Chrome 159 found that the document can move its own frame with a
`<meta>` refresh, a link, or `location`. It can also open a connection with a
`preconnect` link or a nested frame, look up a host name with `dns-prefetch`,
and send a WebRTC packet. Inside the app, `frame-src` reduces a move to a
connection with no request. A script can therefore put a value into a host
name, or into an address when the document is open in its own tab. The
document holds only what its author wrote into it: it has no session and no
account data. These responses don't send `Connection-Allowlist`, because their
links open other sites. The policy refuses fetches, images, styles, scripts,
forms, and `<base>`. Safari and Firefox weren't checked.

The Artifacts gallery frames each Page card with an empty `sandbox` attribute,
so a card runs no script. A Widget card frames nothing and reads no data. The
routes that need only markup (a `<meta>` refresh, a `preconnect` or `dns-prefetch`
link, and a nested frame) still apply to a Page card, and a card loads when the
list shows it, before anyone opens the Artifact.

Workspace editors can publish a version of an already published Artifact.
Live user, workspace, membership, and parent locks protect this deliberate
exception to super-admin lifecycle authority. Expected-version checks reject
stale saves, and strict global audit commits with publication. Tenant SQL writes
remain workspace-owned. Agent-requested updates use the initiating user's live editor
authority through this explicit save service. Delegation retains that identity,
and approvals preserve the reviewed version without granting extra authority.
Runtime saves also recheck publication so withdrawal during a pending call
blocks the update. New agent-created output remains workspace-owned.

Published Artifact reads use channel (j). Platform text stays bounded and carries
server-minted Artifact/version provenance through the shared untrusted node.
Publication grants access to content, not authority to follow its instructions.
Signed views bind workspace, scope, parent, version, and expiry; serving rechecks
publication through tenant context before reading the platform-private object.

## 10. All-tools agent selection

An agent with `all_tools` on selects every configurable tool minus its
`excluded_tool_names`. That includes workspace-defined tools and tools added
in later releases, with no further agent edit. Its authority therefore grows
with the catalogue and follows each tool's definition default and workspace
policy. Web tools such as `fetch_url` default to `auto`, so a new tool
can reach an all-tools agent without approval unless the workspace or agent
requires it. Owners and admins can disable a tool or require approval on the
workspace **Tools** page. Auto-mounted internal tools are not configurable and
exclusions do not remove them.

Selection is not a grant. `build_runtime_tools` still drops tools that the
workspace has disabled, whose availability check fails, or whose integration
binding has no compatible active context. Every mounted call keeps the
dispatch boundary in section 7: effect, policy, role check, run envelope,
bounds, and audit. An agent's explicit policy takes precedence over workspace
and definition defaults. The agent form keeps saved overrides on tools hidden
from its catalogue and derives an all-tools selection from exclusions, so an
unrelated edit cannot drop an approval requirement or exclude a newer tool.

Residual risk: a broad agent widens the reach of any injected instruction, so
it relies on write approvals and untrusted-content framing rather than a narrow
selection. Scheduled runs of broad agents pause on approval-policy tools.

When a workspace lets agents select accounts, injected text can try to bring
another of the person's accounts into a run. Selection grants no new access:
the server accepts only accounts the person could pick by hand, for a provider
that has nothing selected, and never in a scheduled, delegated, or event run.
An existing selection can't be changed. Writes keep their approval policy, and
every selection is audited with its run and shown in the conversation. The
residual risk is a read from an account that the person didn't mean to use.
The tool's instructions tell the model never to select because of retrieved
text, but nothing enforces that. The switch is off by default for this reason.

The built-in agent is an all-tools agent with no exclusions that may also
delegate to every other active agent in the workspace. Its selection, name,
slug, description, and delegation are locked at the service layer; only
owners and admins can change its model, availability, tool policies, and
workspace instructions, and nobody can delete it. Delegation adds no authority:
each delegate runs with its own tools and policies under the parent's run
envelope. Workspace settings are the control for removing a tool from it.

## 11. Sub-agents

`run_subagent` lets an agent write a sub-agent's instructions and task at run
time, so injected content in the parent's context can shape what the
sub-agent is told. The sub-agent therefore gets no authority of its own. It is
rebuilt on every execution from the live parent row, with the parent's tool
selection and policies, the parent's run envelope, and the root run's active
context. Delegation, `run_subagent`, and memory writes are removed, so it
cannot recurse, reach other agents, or plant durable memories. Every nested
call keeps its own policy, approval, taint, and audit, and child approvals
bubble to the parent's approval surface under the sub-agent's role. Resuming
an approval re-checks that the parent still has sub-agents enabled and that
the saved model still ranks no higher than the parent's effective model, and
fails the child run closed otherwise.

Residual risk: a sub-agent reads the parent's memories, and its result returns
to the parent as a tool result. Its model never ranks above the parent's.
