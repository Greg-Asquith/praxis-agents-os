# AI usage accounting

Read this before changing usage recording, cost estimates, or usage routes.
Backend paths are relative to `apps/api/`.

## Ledger and read boundaries

In **AI Usage**, select **Model Pricing** to view the token rates used for
cost estimates. The dialog loads `GET /usage/model-pricing` on demand under
the same owner/admin permissions as other workspace usage reads, and the
model catalogue to name each model. It shows the latest standard rate
effective today in UTC for each priced model, in USD per million input,
cache read, cache write, and output tokens, in the shared data table: search,
column sorting, and tabs for **Available Here** (the models this deployment
offers, shown first and selected by default), **All Models**, and each
provider. A rate of zero shows as a dash, and the hidden **Model ID** column
keeps raw IDs searchable. Historical and future rates, long-context and
regional premiums, and image output charges are outside the table; past
usage keeps its effective-dated estimates.

Standard rates apply from release for [GPT-6.3 Astra](model-providers.md#gpt-63-astra)
on 11 December 2026, [GPT-6.2 Astra and Sol](model-providers.md#gpt-62-astra-and-sol)
on 17 November 2026, and [Gemini 4 Neon](model-providers.md#gemini-4-neon)
on 18 November 2026. Direct Meta Muse Wonder ($4 input, $0.20 cached input, $20
output) and Muse Spark 1.3 ($1.25 input, $0.15 cached input, $4.25 output)
rates apply from 16 December 2026, with no separate cache-write fee listed;
cache writes use the input rate. OpenAI estimates use input, cached input,
30-minute cache writes, and output, at the longer-prompt rates for requests
over 272,000 tokens. Neon uses Gemini API implicit-cache rates, with cache
writes priced from 12 January 2027. Historical GPT-5.6 Sol usage uses
promotional rates from 21 August 2026 through 30 November 2026, returning to
standard rates ($5 input, $0.50 cached input, $6.25 cache write, and $30
output) from 1 December 2026.
See the [GPT-5.6 Sol model card](https://developers.openai.com/api/docs/models/gpt-5.6-sol).

Gemini Helium rates apply from 18 December 2026: $1.50 input, $0.075 cached
input, and $7.50 output per million tokens. From 12 January 2027, cache writes
cost $1.875. See [Helium pricing](model-providers.md#gemini-helium).

Gemini 4 Argon rates apply from 13 October 2026: $2 input, $0.10 cached input,
and $10 output per million tokens. From 1 December 2026, these rates become
$4, $0.20, and $20. Thinking tokens count as output. Implicit caching has no
separate cache-write charge, so that column shows zero. Both transports use
the Gemini API and Vertex `global` rates, plus 10% for usage on Vertex `us`
or `eu`. Billing-credit reconciliation is pending. See
[Argon retirement](model-providers.md#gemini-4-argon-retirement).

Gemini 4 Carbon rates apply from 10 November 2026: $2 input, $0.10 cached
input, and $10 output per million tokens. From 1 December 2026, these rates
become $4, $0.20, and $20. From 12 January 2027, cache writes cost $5 globally
(1.25 times base input), matching the rest of Gemini 4. Thinking counts as
output. Estimates use Gemini API and Vertex `global` rates, plus 10% for usage
on Vertex `us` or `eu`. Vertex promotional-credit reconciliation remains
pending.
See [Carbon pricing and transport limits](model-providers.md#gemini-4-carbon).

Claude Fable 5.2 rates apply from 9 November 2026: $8 input, $0.20 cache read,
$10 five-minute cache write, and $40 output per million tokens. Estimates use
Claude API and Vertex `global` standard rates, plus 10% on other Vertex
locations. See
[Fable pricing and transport limits](model-providers.md#claude-fable-52) for
the one-hour cache rate and fast mode.

Claude Opus 5.6 and Sonnet 5.6 rates apply from 21 December 2026 and match the
5.5 models. See
[model providers](model-providers.md#claude-opus-56-and-sonnet-56). Grok 4.7
rates apply from 30 September 2026: $2 input, $0.50 cached input, and $6 output
per million tokens, doubled for prompts over 200,000 tokens.

GPT-6 Sol, GPT-6 Luna, and Claude Opus 5.5 have base rates effective from
22 September 2026. Claude Sonnet 5.5 rates apply from 28 September 2026 and
GPT-6.1 Sol rates from 29 September 2026. From 7 October 2026, Claude Sonnet
5.5 cache reads cost $0.10 instead of $0.20. Claude Haiku 5.5 rates apply from
7 October 2026; requests over 100,000 tokens cost five times as much. See
[model providers](model-providers.md#claude-haiku-55). GPT-6.1 Terra rates apply from 26 October 2026; see
[model providers](model-providers.md#gpt-61-terra). Claude Sonnet 5 stays at its launch
rate because Anthropic cancelled the 1 September 2026 increase. Models removed
from the catalogue keep their rates for past usage. Historical model rates
retain their original effective dates. See
[model providers](model-providers.md#claude-sonnet-55-and-gpt-61-sol) for
prices and limits. Estimates use standard processing and five-minute cache
writes, except that a row with `details.processing = 'batch'` costs half its
standard token rates, as the OpenAI, Anthropic, and Gemini batch APIs charge.

Two more details keys select a price the same way:

- `details.context_tier` is `standard` or `long`. A `long` row holds the
  requests whose prompt was over the model's long-context threshold, and
  prices at the model's long-context rates. The thresholds are over 100,000
  input tokens for Claude Haiku 5.5, over 272,000 for GPT-6.3, 6.2, 6.1, 6,
  5.6, 5.5, and 5.4, and over 200,000 for Gemini 3.1 Pro, Grok 4.7, and
  Grok 4.20. Other models have no long-context tier.
- `details.region` is the region that served the request: the Vertex
  location for Gemini, Claude, and partner models on Google Cloud, or the
  data residency region of an OpenAI host such as `eu.api.openai.com`. A
  region other than `global` adds 10% to every Claude and Gemini rate, in
  both tiers. OpenAI adds 10% only for models released on or after 5 March
  2026, which covers every GPT model in the price table and the GPT Image
  models, but not `whisper-1` or the `text-embedding-3` models. The price
  table takes a model's first row as its release date. Partner models have
  one price list.

Batch halving applies after the tier and region. A row without either key
prices at the standard `global` rates. Agent runs and text model
helpers record both keys: history summaries, conversation naming, progress
reviews, knowledge base annotation, brand guide reading, memory learning,
native helper tools such as `ask_url` and classifiers, and video
understanding. A memory learning batch
row is one request, so it records the tier of that request beside
`processing = 'batch'`. Image, transcription, and embedding rows record the
region but no tier, and the region applies to their per-image, per-minute, and
per-token rates in the same way. Gemini image models run only on Vertex
`global`. Google lists embedding prices for `global` only, so Google embedding
rows record no region. Chirp 3, video generation, and Runway rows carry neither
key. One-hour cache writes and the Flex and Priority tiers are pending.

The following contracts apply in this area:

- `ai_usage_events` is runtime append-only: `praxis_app` may select and insert,
  but may not update or delete. Its exact cardinality is one row per logical
  agent-run invocation (including each approval resume) and context tier,
  helper invocation and context tier, or embedding API batch; `requests` sums
  provider requests within that row.
  Agent rows count the model responses the run acted on. A model call that
  fails without a response adds no request, and an invocation with no
  usage writes no row. Responses that omit usage still count as requests,
  and the row's details carry `unmeasured_requests`, so its token counts are
  lower bounds.
  Agent usage is transactional with lifecycle settlement, including when
  another actor already recorded the terminal verdict. Helper, embedding, and
  shutdown-only usage use the separate bounded runtime-role AI usage pool.
  Usage details must remain bounded, and the ledger must not become a budget
  or admission-enforcement mechanism.
- Purposes live in the `ai_usage_purposes` table, and `ai_usage_events.purpose`
  is a foreign key to it, so an event with an unknown purpose is refused.
  Each row's `label` is what the usage page shows. Purposes that share a
  label show as one row. Core migrations seed the core purposes, which
  `services/ai_usage/domain.py` names. A deployment adds its own purpose
  with an `app` branch migration that inserts a row, such as
  `INSERT INTO ai_usage_purposes (key, label) VALUES ('report_commentary',
  'Report commentary')`. Core migrations only add rows, so they never remove
  a deployment's purposes. `praxis_app` can read the table but not change it.
- Workspace usage reads use the ordinary tenant runtime session, retain an
  explicit workspace predicate, and price UTC-day buckets before wider folds.
  The `/usage` router is owner/admin-only. Costs are read-time estimates from
  effective-dated public rates; unknown models remain unpriced. Native image
  helpers retain known model/quality/size metadata so GPT Image 2, Gemini
  3.1 Flash Image, and Nano Banana 2.1 output estimates are added to mainline
  helper-model token cost. Unavailable image-model input remains disclosed
  rather than guessed.
- Nano Banana 3 calls record the input, output, and thinking tokens Google
  reports. From 8 December 2026 they're priced at $1.50 per million input
  tokens, $30 per million image output tokens, and $7.50 per million text and
  thinking tokens, following Google's
  [standard pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-nano-banana-3).
  A call that returns several images, such as layers, is one usage row.
- Nano Banana 2.1 uses an effective-dated 1K image-output estimate of $0.0336
  from 6 October 2026, following Google's
  [standard pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-nano-banana-2.1).
  Its aggregated text and image tokens remain unpriced because the ledger
  cannot separate their rates. Historical Gemini 3.1 Flash Image output
  estimates remain unchanged.
- Progress reviews record under `run_review`, one row per reviewer call,
  attributed to the run that reached its step limit. OpenAI Decisions rows,
  refusals included, carry the reported input, cached, and output tokens and
  price at `gpt-6-luna` token rates; Decisions-specific rates are pending.
  Gemini Decisions rows carry input tokens only and price at
  `gemini-decision-2`'s $0.10 per million input tokens.
- `memory_dreaming` records learning from past conversations: one
  row per extraction call, with the conversation, and one per scope's
  consolidation call. Each run also sums its tokens in
  `memory_dream_runs.usage_totals`. A request that ran in a provider batch
  is recorded when its result is read, in the same transaction as the
  run's step, with `details.processing = 'batch'` and an event ID derived
  from the batch and request, so a repeated read records it once. Candidate embeddings record under
  `embedding_memory_dedup`. The usage page labels the purpose "Learning from
  conversations".
- Reading a brand guide into a draft Brand Kit records one
  `brand_kit_extraction` row per attempt, with the kit and guide File IDs in
  its details, attributed to the person who started it. The usage page labels
  the purpose "Brand Kits".
- A model call from an Artifact records one `artifact_model_call` row, with
  the Artifact's ID and the call's key in its details, attributed to the
  person who clicked. The usage page labels the purpose "Artifacts".
- Video helpers record under `video_understanding`, `video_generation`, or
  `video_transcription`, with tokens as the provider reports them.
  `generate_video` and `edit_video` record one `video_generation` row per
  paid call, with
  `media_model` and `media_generation_id` in its details. Omni 1.2 Flash bills
  by token: input at $1.50 a million and video output at $12, with thinking
  tokens counted as output at the video rate (Google lists $9 for them).
  A row priced by tokens counts as a priced video generation. A generation
  that failed after it started records one request with unknown tokens,
  because Google may bill it. A video row without a token price counts as
  `unpriced_video_generations`, displayed as **Incomplete video outputs**.
  Speech-to-text bills per audio minute: a `video_transcription` row carries
  `audio_seconds`, and reads price Chirp 3 ($0.016) and `whisper-1`
  ($0.006) from `AUDIO_INPUT_PRICES`, effective from 13 October 2026, and
  count its requests as priced. Gemini transcription rows are priced by
  their tokens like any other Gemini call.
- Direct GPT Image 2.5 and 2.6 requests record one invocation under Flare or Sunburst,
  with no Luna token charge. Returned input/output totals and bounded
  text/image modality details are retained. Missing usage stays unknown;
  attempted requests still record an invocation. Reads sum each bucket's
  `input_image_tokens` and `output_text_tokens` details and price the tokens
  from `IMAGE_TOKEN_PRICES`. Rates apply from 8 September 2026 for 2.5 and
  4 November 2026 for 2.6. Both cost $5 for text input, $8 for image input,
  and $30 for image output per million tokens. Text output is unbilled. See
  [image pricing](https://developers.openai.com/api/docs/pricing#image-generation).
  The Images API reports no cached input, so all input is priced uncached. A
  row without modality details prices its input at the text rate. These calls
  count as priced image generations. Historical Responses helper rows retain
  their helper-token costs; historical GPT Image 2 output estimates remain
  unchanged.
- Runway bills in credits ($0.01 each) and reports each task's charge.
  Runway image and video rows record one request with no tokens and the
  charge in `details.billed_usd`; reads add the summed `billed_usd` to the
  bucket's cost and count the row as a priced image or video generation. A
  refused or failed task Runway charged is recorded the same way, and a
  Runway video row without a reported charge counts as unmeasured. Any provider
  that reports its own charge can use the same detail.
- Meta reports no charge for media, so Praxis works out `details.billed_usd`
  from the media catalogue's price for the route. Muse Image 2 is priced for
  each returned image, and a refused or failed call isn't. Muse Video 2 is
  priced by the finished clip's length plus its input clips' length, whether or
  not the clip could be saved. Meta's docs don't say whether a failed job is
  billed, so one counts as unmeasured.
- Platform usage reads are confined to `services/ai_usage/platform_queries.py`,
  use the sanctioned maintenance session, and set each transaction read-only
  before its first query. The `/platform-usage` router is super-admin-only;
  it exposes aggregate usage and workspace/user/model/purpose attribution but
  never workspace content. Platform-owned costs appear under **Platform** in
  the workspace breakdown. Workspace usage reads and budgets exclude them.


## Platform ingestion accounting

Usage events and monthly embedding counters carry an explicit `scope`.
Workspace ownership requires a workspace ID. Platform ownership requires no
workspace ID and maintenance-only writes. Platform events retain provider,
model, purpose, and optional acting user. They accept `kb_annotation` and
`embedding_kb_ingest`, and reject agent, run, and conversation provenance.
Query embeddings remain owned by the requesting workspace.

`embed_texts` requires a maintenance session for explicit platform scope.
Its durable recorder commits the platform ledger event and embedding counter
in one maintenance transaction, including known usage from partial failures.
The caller's rollback cannot remove those costs. Workspace recording retains
the bounded runtime metering pool and existing soft embedding-token budget.
The shared helper meter accepts platform annotation only with an explicit
maintenance session. Platform Knowledge authoring queues separate actor-owned
ingestion and embedding jobs that use this accounting path. Discarding stale
processing output or rolling back document changes retains recorded provider
usage. Annotation and embedding events attribute usage to the job's initiating
administrator, including when another administrator reprocesses the document.
The document retains its original creator. See
[Knowledge sources](knowledge-sources.md#platform-authoring-and-ingestion)
for the processing and publication contract.

`PLATFORM_INGESTION_MONTHLY_CALL_BUDGET` defaults to 1,000 and accepts values
from one to 1,000,000. Before each platform embedding batch or annotation helper
invocation, a separate maintenance transaction atomically reserves one call
in `platform_ingestion_usage`. Concurrent workers share the same UTC-month
counter. Exhaustion or reservation failure stops the call before provider I/O.
Failed attempts and interrupted work retain their reservation. Empty embedding
input does not reserve a call. The counter grants no runtime access and does
not use the usage ledger for admission.

This is a call admission limit, not a dollar or token cap. Each embedding batch
retains the configured text-count and per-text character bounds. Provider
request counts, retries, and returned tokens remain separate usage measures.
Annotation callers retain their bounded chunk and model-call contracts.
Changing the setting applies to subsequent admissions. A new UTC month starts
a separate counter without deleting prior accounting.

## Invocation settlement

Image tools retain their existing invocation meters. Pydantic AI 2.66's
direct image adapters return usage only after accepting image output. Empty
OpenAI responses and empty or content-filtered Google responses can contain
usage that the adapters discard when raising. Switching to result-only
metering loses those counters. Retain the OpenAI SDK adapter and Google
Agent helper until the public direct API exposes failed-response usage.
Do not replay image requests to recover accounting or add `result.cost()`
to the ledger. Image pricing and historical price records remain unchanged.

Each execution and approval continuation receives a server-owned invocation
UUID before execution. Its agent usage event IDs derive from the run ID,
invocation ID, purpose, and context tier. Repeated insertion of a matching
event is a no-op.

Tiers apply per request, so the run classifies each model response as it
arrives, in an `after_model_request` hook. A response whose `input_tokens`,
cached tokens included, is over the threshold adds to the invocation's long
tally. At settlement, the long row holds that tally and the standard row holds
the rest of the invocation's own delta, so the two rows sum to the single row
recorded before tiers existed. A response that omits usage, or a request cut
off before its response completes, counts as standard. A request that runs a
server-side tool, such as native web search, is classified by the
`input_tokens` its provider reports. Anthropic server-side compaction folds
its iterations into that count, so such a request can classify as long when
each iteration was under the threshold.
A conflicting payload records bounded mismatch evidence and never updates
the existing ledger row. Other callers retain their generated event IDs.

Delegated invocations share the cumulative provider usage object. Each child
captures its entry baseline and freezes its final delta before awaiting
finalisation. It adds that interval once to its parent's fixed-size in-memory
aggregate. Each invocation freezes its own delta less child intervals, so
attribution does not depend on whether a child ledger transaction commits.
Normal and interrupted settlement use the same frozen payload and event ID.
Approval continuations capture a fresh baseline and identity.

Finalisation writes are bounded and best-effort. Missing child usage stays
attributed to that child even if its insert fails; the parent's model is never
charged for that interval. Exhausted persistence logs the run, invocation, provider, model, and
counters as accounting-incomplete evidence. A later insertion of the same
payload remains idempotent. Total database failure can leave ledger gaps;
the runtime does not replay external effects to reconstruct accounting.
