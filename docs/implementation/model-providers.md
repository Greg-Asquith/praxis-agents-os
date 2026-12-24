# Model providers and transports

Read this before changing model resolution, credentials, Vertex routing,
or model HTTP retries. Backend paths are relative to `apps/api/`.

## Catalogue and provider clients

LLM providers live in `services/agents/models/`. The catalogue in
`registry.py` is the single source of truth for available models;
`factory.py` builds pydantic-ai models per provider. Resolve credentials
only through the `provider_api_key` seam. Never rely on implicit env
pickup. Direct providers share the retrying HTTP client
(`retrying_http_client()`), which uses HTTPX2. OpenAI image calls and direct
embedding adapters use the same transport. Vertex partner authentication and
endpoint-bound Mistral clients also use HTTPX2.

Import a provider SDK (Google, OpenAI, Anthropic, or Ollama) only inside the
code path that uses it: the factory builder, the Vertex client getter, the
embedding provider, the transcription provider, or the native tool's provider
branch. The SDKs are large,
so loading them at import time slows every cold start, and a deployment should
load only the providers it calls. The clean-process test in
`tests/contract/test_entrypoint_imports.py` fails if startup loads any of them.

### Meta Model API (`META_AI_API_KEY`) and Muse models

Meta can run directly through the Meta Model API (`https://api.meta.ai/v1`)
using `META_AI_API_KEY`, or through Google Cloud Vertex AI when
`VERTEX_PARTNER_MODELS_ENABLED=true` lists one or more `meta:*` aliases. Explicit
Vertex Meta listings take precedence over `META_AI_API_KEY`, matching Google
and Anthropic. Direct Meta works alongside Vertex partner models from other
providers (such as Mistral or xAI) when `VERTEX_PARTNER_MODELS` omits `meta:*`.

Direct Meta serves the Muse text models through Pydantic AI's `MetaProvider`
and `OpenAIResponsesModel` on the shared retrying HTTP transport. Vertex-only
Llama 4 MaaS entries (`llama-4-maverick` and `llama-4-scout`) set
`supports_direct=False` so they stay hidden on direct Meta and fail resolution
if named explicitly.

The following specifications and list rates come from
[dev.meta.ai](https://dev.meta.ai/docs/models), checked on 16 December 2026
(USD per million tokens):

| Model and API ID | Type | Context | Input / cached input / output |
| --- | --- | --- | --- |
| Muse Wonder, `muse-wonder-1.0` | Powerful | 1,048,576 | $4 / $0.20 / $20 |
| Muse Spark 1.3, `muse-spark-1.3` | Standard | 1,048,576 | $1.25 / $0.15 / $4.25 |
| Muse Ember 1.1, `muse-ember-1.1` | Light | 1,048,576 | $0.07 / $0.002 / $0.35 |

All three accept text and images, return text, support streaming, tools, and
structured output, and keep reasoning always on (`minimal` through `max`;
disabled thinking sends `minimal`). `api.meta.ai` accepts `tool_choice="auto"`
only. Pydantic AI 2.82 profiles `muse-wonder-1.0`, `muse-spark-1.3`, and
`muse-ember-1.1` natively; `provider_model_profile` adds `store=false` and
empty native tools only when running Muse on Vertex. `META_AI_API_KEY` also
exposes **Muse Image 2** (`muse-image-2.0`, $0.01 per successful image, see
[Native tools](native-tools.md#media-model-catalogue)) and **Muse Video 2**
(`muse-video-2.0`, $0.08 per second output and input, see
[Video tools](video-tools.md#generation)) on the `meta` media route. Live calls
against `api.meta.ai` remain unverified with a Praxis key.

### Claude Opus 5.6 and Sonnet 5.6

Anthropic released `claude-opus-5-6` and `claude-sonnet-5-6` on 21 December
2026. Opus 5.6 is the Anthropic **Powerful** default and Sonnet 5.6 the
**Standard** default. Opus 5.5, Sonnet 5.5, and Sonnet 5 stay selectable, and
Anthropic hasn't deprecated them. These details come from the
[Opus](https://platform.claude.com/docs/en/models/opus-5-6/overview) and
[Sonnet](https://platform.claude.com/docs/en/models/sonnet-5-6/overview)
overviews and the
[pricing page](https://platform.claude.com/docs/en/about-claude/pricing),
checked on 24 December 2026.

Both accept text and images, return text, and have a 1,000,000-token context,
128,000 maximum output tokens, and an October 2026 knowledge cutoff. Prices
match the 5.5 models, in USD per million tokens:

| Model | Input | Cache read | Five-minute cache write | Output |
| --- | --- | --- | --- | --- |
| `claude-opus-5-6` | $4 | $0.20 | $5 | $20 |
| `claude-sonnet-5-6` | $2 | $0.10 | $2.50 | $10 |

Opus 5.6 requires 30-day data retention unless Anthropic approves zero data
retention for it. Without that, the Claude API returns HTTP 400. On Google
Cloud, requests return HTTP 403 until the project
[turns on data sharing](https://platform.claude.com/docs/en/build-with-claude/claude-models-on-google-cloud/google-managed#data-sharing),
which gives Anthropic access to prompts and responses. Opus 5.5 has no such
requirement, so choose it for those deployments. Sonnet 5.6 has none either.

Thinking is always on, with `medium` default effort. Both models reject
disabled and budget-based thinking, forced tool choice, and non-default
sampling settings. A replayed thinking block whose earlier turns changed
returns HTTP 400, which the SDK's single stale-block retry covers. Thinking
summaries arrive after the reasoning ends instead of streaming during it, so
the transcript can show no thinking text for longer than on 5.5. A response
that can't match its schema stops with `schema_enforcement_failed`, and
Pydantic AI discards its content. Pydantic AI 2.84 is the first release with
these profiles: earlier releases let both models disable thinking and force
tools.

Google Cloud serves both from `global`, `us`, and `eu` under the same IDs.
Enable each model in Model Garden and add it to `ANTHROPIC_VERTEX_MODELS`.
Live access hasn't been checked with a Praxis key or project.

### Gemini Helium

Google released `gemini-helium` on 18 December 2026 as the successor to
`gemini-4-hydrogen`. Its name and ID have no "4", though Google documents it
with the Gemini 4 family. The following details come from the
[Gemini API model page](https://aistudio.google.com/docs/models/gemini-helium),
[migration guide](https://aistudio.google.com/docs/whats-new-gemini-helium),
[Google Cloud model page](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/helium),
and [Google Cloud developer guide](https://docs.cloud.google.com/gemini/platform/models/guides/gemini-helium),
checked on 18 December 2026.

Helium accepts text, images, audio, video, and documents, returns text, and
supports function calls, structured output, Google Search, and URL context.
Input, thinking, and output share a 1,048,576-token context, with 65,536
output tokens by default. Output beyond that needs background execution, which
Praxis doesn't use.

Vertex serves Helium from `global` and `us` only. Google's guide says `eu`
isn't supported and recommends Hydrogen or Neon there. Google's Standard
default, and the model its helpers use, is therefore the first catalogued
Standard model that the deployment can default to:

| Transport and `GOOGLE_VERTEX_LOCATION` | Default | Helium in the picker |
| --- | --- | --- |
| Gemini API | Helium | Yes |
| Vertex `global` or `us` | Helium | Yes |
| Vertex `auto` | Hydrogen, from `eu` | Yes, served from `global` |
| Vertex `eu` | Hydrogen | No |

`is_default_candidate` in `utils.py` applies this rule to provider type
defaults and sub-agent tiers. `google_standard_model` in `resolution.py`
applies it to web search, page questions, Gemini transcription, and video
understanding. Choosing Helium by name under `auto` sends that agent's
requests outside the EU endpoint. Saved agents and workspace defaults that
name 3.8 Flash keep it.

Helium accepts `minimal`, `low`, `medium`, `high` (the default), and `xhigh`
thinking. Google doesn't document turning thinking off, so disabled thinking
sends `minimal`. It rejects `thinking_budget` and penalties, and ignores
custom temperature and top-p. Pydantic AI 2.84 supplies these levels, and
`provider_model_profile` adds the always-on-thinking flag. 3.8 Flash defaults to
`medium`, so Helium can bill more thinking tokens for the same request.
Transcription sends `medium` to leave room for a full audio chunk's output.

The [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-helium)
lists $1.50 input, $0.075 cache read, and $7.50 output per million tokens,
the same as Hydrogen. Cache writes cost $1.875 from 12 January 2027. Through
31 December 2026, 3.8 Flash costs half as much for input and output. From
1 January 2027 its input and output rates match Helium's, and its cache reads
cost $0.15. [Google Cloud pricing](https://cloud.google.com/vertex-ai/generative-ai/pricing)
lists the same `global` rates and adds 10% for `us`.

On 18 December 2026, small live calls from Praxis succeeded on the Gemini API
and Vertex `global`: a tool loop with structured output at `minimal` and
`xhigh`, and a sampled video range with static processing. Google Search
succeeded on Vertex. Vertex `us`, URL context, transcription, and long video
haven't been checked live.

### GPT-6.3 Astra

OpenAI released `gpt-6.3-astra` on 11 December 2026. It is the OpenAI **Max**
default, with `gpt-6.2-astra` and `gpt-6-astra` remaining selectable. It
has a 1,050,000-token context, with up to 922,000 input and 128,000 output
tokens, and an 18 May 2026 knowledge cutoff. It accepts text, images, audio,
and video inputs, returns text, and supports streaming, function calls, and
structured output through the Responses API. See the
[GPT-6.3 Astra model card](https://developers.openai.com/api/docs/models/gpt-6.3-astra)
and [OpenAI pricing](https://developers.openai.com/api/docs/pricing), checked
on 16 December 2026.

Standard prices match `gpt-6.2-astra` for prompts up to 272,000 input tokens:
$8 input, $0.40 cached input, $10 30-minute cache write, and $40 output per
million tokens. Above 272,000 input tokens, input and cache rates double and
output costs 1.5 times the base rate for the whole request. Usage estimates
apply these rates per request.

`gpt-6.3-astra` keeps reasoning always on, accepts `low` through `max`, and
rejects `none` and `minimal`. Pydantic AI 2.82 profiles `gpt-6.3-astra`
natively, including always-on reasoning, `phase`, prompt cache breakpoints, and
native `tool_search`. Persistent reasoning mode and live account access remain
unverified with a Praxis key.

### Muse Ember 1.1

Google Cloud lists Meta's `muse-ember-1.1` as a partner model in Preview from
8 December 2026. It is proprietary: Meta publishes no weights. It is a Meta
**Light** option listed after Llama 4 Scout, so Scout stays the Light default.
The [Google Cloud model card](https://docs.cloud.google.com/gemini/platform/models/partner-models/meta/muse-ember-1-1)
and [Meta models guide](https://docs.cloud.google.com/gemini/platform/models/partner-models/meta),
checked on 8 December 2026, give these details. Ember accepts text and images,
returns text, and supports function calls and structured output. It has a
1,048,576-token context and generates up to 524,288 tokens. Audio, video, and
PDF inputs are unsupported.

Vertex serves Muse only through the publisher's stateless Responses API on
`global`, at `publishers/meta/v1/responses`, with the bare model ID. Chat
Completions, stored responses, batch prediction, and Provisioned Throughput
are unsupported. `tool_choice` accepts `auto` only. Reasoning is always on:
effort accepts `minimal` through `max`, and the provider default is `max`.
Disabled thinking sends `minimal`.

Praxis uses Pydantic AI's `MetaProvider` and `OpenAIResponsesModel` with the
shared partner credentials. Pydantic AI 2.82 profiles Muse Spark, Wonder, and
Ember natively, and `provider_model_profile` adds `store=false` and empty
native tools on Vertex: Vertex rejects OpenAI's `tool_search` tool with HTTP
400, so tool search runs locally. Praxis keeps the provider's built-in tools and
MCP support outside its governed tool catalogue.

Usage estimates use Meta's list rates of $0.07 input, $0.002 cached input,
and $0.35 output per million tokens, with no long-prompt premium. See
[Meta's announcement](https://dev.meta.ai/resources/blog/build-with-muse-ember-1-1).
Google's partner pricing page listed the same Vertex rates on 18 December 2026.
Both list an introductory free period to 15 December 2026 that estimates don't
apply. On 8 December 2026 a Praxis project reached
the endpoint with the model enabled. A completed run, streaming, and the
remaining profile settings remain unverified. To expose the model, enable
it in Model Garden and add `meta:muse-ember-1.1` to `VERTEX_PARTNER_MODELS`.

### GPT-6.2 Astra and Sol

OpenAI released both models on 17 November 2026. Astra is a **Max** option and
Sol is the OpenAI **Powerful** default. Both accept text and images, return
text, and support streaming, function calls, and structured output through the
Responses API. Each has a 1,050,000-token context, with up to 922,000 input and
128,000 output tokens. See the
[Astra](https://developers.openai.com/api/docs/models/gpt-6.2-astra) and
[Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol) model cards.

Standard prices are in USD per million tokens for prompts up to 272,000
input tokens. The model and pricing checks took place on 19 November 2026.

| Model | Input | Cached input | 30-minute cache write | Output |
| --- | --- | --- | --- | --- |
| `gpt-6.2-astra` | $8 | $0.40 | $10 | $40 |
| `gpt-6.2-sol` | $2 | $0.10 | $2.50 | $10 |

Above that threshold, input and cache rates double and output costs 1.5 times
the base rate for the whole request. Usage estimates apply these rates per
request.
Pydantic AI 2.80 supplies the reasoning profiles. Both models accept `low`
through `max` and map disabled or minimal thinking to `low`. OpenAI returned
both IDs to the configured account. See [OpenAI pricing](https://developers.openai.com/api/docs/pricing)
and the [GPT-6.2 migration guide](https://developers.openai.com/api/docs/guides/latest-model).

### Gemini 4 Neon

Google released `gemini-4-neon` on 18 November 2026. It is Google's **Powerful**
default. Neon accepts text, images, documents, audio, and video
and supports streaming, function calls, and structured output. Input, thinking,
and output share a 1,048,576-token context. A foreground segment can generate
up to 65,536 tokens. Long-decode continuation and billing remain unverified
in Praxis. See the [Google Cloud model card](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/4-neon).

The Gemini API and Vertex returned the model to the configured accounts on
19 November 2026. Vertex supports `global`, `us`, and `eu`; automatic routing
uses `eu`. Pydantic AI 2.80 supplies Neon's four thinking levels on both
transports, and `provider_model_profile` adds its always-on-thinking flag.
Both transports accept `low`, `medium`, `high` (the provider default), and
`xhigh`. See the
[Vertex developer guide](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/guides/gemini-4-neon).

Usage estimates use the Gemini API rates of $3 input, $0.15 cached input,
and $15 output per million tokens. Implicit caching has no separate write
charge on that API. Vertex regional rates are $3.30, $0.165, and $16.50,
respectively. Vertex lists cache writes from 12 January 2027 at $3.75 globally
and $4.125 regionally. Estimates apply the regional premium to usage on
Vertex `us` or `eu`, and the cache-write rate from 12 January 2027. See [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing)
and [Vertex pricing](https://cloud.google.com/model-garden/pricing).

### Claude Fable 5.2

The [model overview](https://platform.claude.com/docs/en/models/fable-5-2/overview),
[pricing](https://platform.claude.com/docs/en/about-claude/pricing), and
[Google Cloud model card](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/partner-models/claude/fable-5-2),
checked on 11 November 2026, list `claude-fable-5-2` from 9 November 2026.
Both transports use that ID. It has a 1,000,000-token context window,
128,000 maximum output tokens, and a June 2026 knowledge cutoff. It accepts
text and images, returns text, and supports streaming, tools, and structured
output. Fable 5.2 is the Anthropic **Max** default when available. Fable 5.1
and Fable 5 remain selectable.

Standard prices are $8 input, $0.20 cache read, $10 five-minute cache write,
and $40 output per million tokens, effective from 9 November 2026. One-hour
cache writes cost $16. Estimates use Claude API and Vertex `global` standard
rates, plus 10% for usage on a Vertex location other than `global`.
One-hour cache writes and fast-mode charges remain outside the estimates. Fast mode costs $16 input
and $80 output per million tokens on the Claude API. Vertex fast-mode requests
remain pending because the installed SDK suppresses the speed setting there.

The [migration guide](https://platform.claude.com/docs/en/models/fable-5-2/migration-guide)
requires always-on adaptive thinking and rejects forced tool choice and
non-default sampling settings. Effort accepts `low`, `medium`, `high`,
`xhigh`, and `max`, with `high` as the default. Catalogue settings request
summarised thinking. Pydantic AI 2.67 covers the family settings, output
limit, forced-tool restriction, thinking-block binding, and direct fast-mode
support without a local profile override. Structured results use
native JSON schema output. Prefix-binding failures use the SDK's existing
single retry with stale-block recovery.

Google Cloud supports `global`, `us`, and `eu`; Praxis uses the configured
`ANTHROPIC_VERTEX_LOCATION`, which defaults to `global`. Enable the model in
Model Garden and add `claude-fable-5-2` to `ANTHROPIC_VERTEX_MODELS` to expose
it on Vertex. Live access remains unverified with a Praxis key or project.
Fable 5.2 requires 30-day data retention unless Anthropic expressly authorises
an exception. Structured output with customer-managed encryption keys is
unsupported. Provider-native computer use and advisor tools remain outside
Praxis's governed tool catalogue.

### GPT-6.1 Terra

The [model page](https://developers.openai.com/api/docs/models/gpt-6.1-terra),
[pricing page](https://developers.openai.com/api/docs/pricing), and
[changelog](https://developers.openai.com/api/docs/changelog), checked on
5 November 2026, list `gpt-6.1-terra` from 26 October 2026. It has a
1,050,000-token context window, 922,000 maximum input tokens, 128,000 maximum
output tokens, and a 1 June 2026 knowledge cutoff. It accepts text and images,
returns text, and supports streaming, function calls, and structured output.
Tool calls require Responses, which Praxis uses.

For prompts up to 272,000 tokens, Terra costs $1 input, $0.05 cache read,
$1.25 30-minute cache write, and $5 output per million tokens. Longer prompts
use the same multipliers as GPT-6 Sol. Usage estimates apply them per request.

Terra is an OpenAI **Standard** model listed after GPT-6 Luna, so Luna stays
the Standard default. Terra accepts `none` to `max` reasoning efforts with
`medium` as the default. Pydantic AI 2.66 profiles it like GPT-6 Sol. Live
access hasn't been checked with a Praxis key.

### Gemini 4 Hydrogen

The [Gemini API model page](https://ai.google.dev/gemini-api/docs/models/gemini-4-hydrogen),
[release notes](https://ai.google.dev/gemini-api/docs/changelog), and
[Google Cloud model page](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/4-hydrogen),
checked on 13 November 2026, list `gemini-4-hydrogen` as generally available
from 12 November 2026. Both transports use the same ID. On 13 November 2026,
the Gemini API model list with the Praxis key returned Hydrogen with a
1,048,576-token input limit and a 65,536-token output limit. On 18 December
2026, a tool loop, Google Search, and a sampled video range succeeded on Vertex
`eu`. Hydrogen is a **Standard** model listed after
[Gemini Helium](#gemini-helium), and the Standard default where Vertex routes
Gemini to the EU.

Hydrogen accepts text, images, audio, video, and PDFs, and supports function
calls and structured output. Vertex supports `global`, `us`, and `eu`;
`GOOGLE_VERTEX_LOCATION=auto` selects `eu`. Google documents `low`, `medium`,
`high` (the default), and `xhigh` thinking. It rejects `minimal` and
`thinking_budget`. Pydantic AI 2.80 supplies all four levels. Praxis marks thinking as
always enabled. Disabled or minimal thinking sends `low`.

The [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-4-hydrogen)
lists standard prices of $1.50 input, $0.075 cache read, and $7.50 output per
million tokens. Through 31 December 2026, 3.8 Flash costs half as much for
uncached input and output. On 1 January 2027 its input and output rates
match Hydrogen's, and its cache reads rise to $0.15. Thinking tokens count as output. Implicit
caching has no separate write charge. Long decode is pending, as it is for Carbon.

### Gemini Decision 2

`gemini-decision-2` serves only the
[Gemini Decisions API](https://ai.google.dev/gemini-api/docs/decisions-api),
on the Gemini Developer API (`v1beta`) and Vertex (`v1beta1`). Google released
it on 15 December 2026. It isn't a selectable agent model. On Vertex it is in
[Preview](https://docs.cloud.google.com/gemini/platform/models/gemini/decision)
on `global`, `us`, and `eu`, and `GOOGLE_VERTEX_LOCATION=auto` uses `eu`. During
Preview, Google makes no data residency commitment for it, even on `us` and
`eu`. Praxis uses it, through Pydantic AI's `GoogleDecisionsModel`, for progress reviews (see
[agent runs](agent-runs.md)) and as Google's default classifier model (see
[native tools](native-tools.md)). The registry keeps it in a separate
Decisions-only list. It takes up to 262,144 input tokens, returns zero
output tokens, and has no context caching or Batch API support. The
[pricing page](https://ai.google.dev/gemini-api/docs/pricing#gemini-decision),
checked on 18 December 2026, lists $0.10 per million input tokens, the same as
version 1. [Google Cloud](https://cloud.google.com/vertex-ai/generative-ai/pricing)
lists $0.10 on `global` and $0.11 elsewhere. Live `choice` questions succeeded
on the Gemini API and on Vertex `eu` and `global` on 18 December 2026.

Decision 2 replaces `gemini-decision-1`. Google hasn't deprecated version 1,
but describes version 2 as more accurate and faster. Version 2 changes the
confidence of `noul` and `score` answers. Praxis asks only `choice` questions,
so `AGENT_RUN_PROGRESS_REVIEW_MIN_CONFIDENCE` keeps its default. Google
recommends recalibrating thresholds on your own traffic, which is pending.
Migration `core_0105` moves saved classifiers to version 2. Downgrading keeps
version 2. Historical price rows remain. Apply the migration and replace any
`NATIVE_CLASSIFIER_MODEL=gemini-decision-1` override before restarting the API
and worker.

### Gemini 3.1 Pro retirement

The Gemini API serves Gemini 3.1 Pro only as `gemini-3.1-pro-preview`. On 13
November 2026, its model list had no `gemini-3.1-pro`, so the catalogue alias
returned 404 on the direct transport. The catalogue drops it for
`gemini-4-argon`, which is GA, has the same **Powerful** type, and costs less
for output. Migration `core_0079` moves saved agent selections, Google
workspace defaults, and classifier models to Argon, including inactive and deleted agents. Both
models accept `low`, `medium`, and `high` thinking, so saved settings stay
valid. Downgrading leaves Argon selections in place. Historical price rows
remain.

### Gemini 4 Carbon

The [Gemini API model page](https://ai.google.dev/gemini-api/docs/models/gemini-4-carbon),
[release notes](https://ai.google.dev/gemini-api/docs/changelog), and
[Google Cloud model page](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/4-carbon),
checked on 10 November 2026, list `gemini-4-carbon` as generally available
from that date. Both transports use the same ID. Carbon is Google's **Max**
default.

Carbon accepts text, images, audio, video, and PDFs, returns text, and supports
streaming, function calls, and structured output. Input, thinking, and output
share a 1,048,576-token context window. The knowledge cutoff is March 2026.
Vertex supports `global`, `us`, and `eu`; `GOOGLE_VERTEX_LOCATION=auto` selects
`eu`. Unsupported locations fail before client construction. Live access
hasn't been checked with a Praxis API key or Vertex project.

Carbon accepts `low`, `medium` (the provider default), and `high` thinking.
Pydantic AI 2.67 supplies Carbon's supported levels, and
`provider_model_profile` adds its missing always-on-thinking flag.
The UI's `minimal` preference and disabled thinking both send `low`.
Explicit `thinking_budget` and `MINIMAL` settings are unsupported. Google
ignores temperature, top-p, and top-k. Only implicit caching is supported,
with a 4,096-token minimum. See the
[Carbon migration guide](https://ai.google.dev/gemini-api/docs/whats-new-gemini-4-carbon).

Praxis uses ordinary `generateContent` and `streamGenerateContent` calls.
Google Cloud documents per-segment output limits of 65,536 streaming tokens
and 32,768 non-streaming tokens, including thinking. Long decode up to the
shared context limit remains pending verification of continuation handling,
cumulative usage, and context accounting. Provider-native computer use and
agentic video processing remain outside Praxis's governed tools.

The [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-4-carbon)
and [Google Cloud pricing](https://cloud.google.com/model-garden/pricing),
checked on 10 November 2026, list these standard prices in USD per million tokens:

| Transport | 10-30 November 2026: input / cache read / output | From 1 December 2026: input / cache read / output |
| --- | --- | --- |
| Gemini API and Vertex `global` | $2 / $0.10 / $10 | $4 / $0.20 / $20 |
| Vertex `us` and `eu` | $2.20 / $0.11 / $11 | $4.40 / $0.22 / $22 |

Thinking tokens count as output. Implicit caching has no separate write charge
until 12 January 2027, when all Gemini 4 models charge 1.25 times the base
input rate for cache writes ($5 globally and $5.50 regionally for Carbon).
Usage estimates use Gemini API and Vertex `global` rates, plus 10% for usage on
Vertex `us` or `eu`, and apply the cache-write rate from 12 January 2027.
Vertex promotional-credit reconciliation remains pending. Flex, Priority, and
grounding charges remain outside standard token estimates.

### Gemini 4 Argon retirement

On 15 December 2026 the Gemini API starts routing Argon requests to Carbon.
Praxis uses `gemini-4-neon` for the **Powerful** tier on both Google
transports. Neon supports Argon's input types, tools, thinking levels and
Vertex locations. Its standard input and output rates are lower than Argon's
December rates. Google lists a separate lifecycle for Vertex. See the
[Gemini API deprecation notice](https://aistudio.google.com/docs/deprecations#gemini-4-models)
and the [Vertex lifecycle](https://docs.cloud.google.com/gemini/platform/models/model-versions).

Migration `core_0098` moves saved Google Argon selections to Neon for agents,
workspace defaults and classifiers. It includes inactive and deleted records.
Downgrading keeps the Neon selections because the original choice is lost.
Historical usage retains Argon's prices. Before restarting the API and worker,
apply the migration and replace any explicit `gemini-4-argon` environment
overrides with `gemini-4-neon`.

### Gemini Flash retirement

The catalogue excludes `gemini-3.6-flash` and `gemini-3.7-flash`.
Google's **Standard** default is now [Gemini Helium](#gemini-helium), and
`gemini-3.8-flash` remains selectable. Historical price rows remain for past usage estimates.
Migration `core_0065` moves saved agent selections and Google workspace
defaults from either retired model to 3.8. It includes inactive and deleted
agents, and agents whose provider comes from a default. Other explicit
providers and models remain unchanged. Downgrading leaves upgraded selections
in place because the original version cannot be recovered reliably.

Explicit environment overrides require a configuration update before restarting
the API and worker. The migration does not edit environment files.

### Claude Haiku 5.5

The following specifications come from the
[model overview](https://platform.claude.com/docs/en/about-claude/models/overview)
and [pricing](https://platform.claude.com/docs/en/about-claude/pricing) pages,
checked on 7 October 2026. `claude-haiku-5-5` is the API ID and the Google Cloud
ID. It has a 1,000,000-token context window, 128,000 maximum output tokens, and
a June 2026 knowledge cutoff. It accepts text and images, returns text, and
supports streaming, tools, and structured output.

Haiku 5.5 prices depend on prompt length. Token prices are USD per million
tokens, shown as input / cache read / five-minute cache write / output:

| Transport | Prompts up to 100,000 tokens | Prompts over 100,000 tokens |
| --- | --- | --- |
| Claude API, and Google Cloud `global` | $0.10 / $0.01 / $0.125 / $0.50 | $0.50 / $0.05 / $0.625 / $2.50 |
| Google Cloud `eu` multi-region | $0.11 / $0.011 / $0.1375 / $0.55 | $0.55 / $0.055 / $0.6875 / $2.75 |

The Google Cloud `eu` rates apply the 10% premium that Anthropic's pricing page
documents for regional and multi-region endpoints; Google's partner pricing page
confirmed them on 30 November 2026. A request over 100,000 tokens pays the
longer-prompt rate for its whole prompt, cache hits included. One-hour cache
writes cost twice the input rate. Agent-run and helper estimates apply the
longer-prompt rate per request and the `eu` premium; see
[AI usage](ai-usage.md#ledger-and-read-boundaries).

Haiku 5.5 uses adaptive thinking with `medium` default effort and accepts
`low` through `max`. It rejects budget-based thinking and non-default sampling
settings. Disabled thinking is accepted only at `high` effort or below. Unlike
Opus 5.5 and Sonnet 5.5, it accepts forced tool choice, but a forced call skips
thinking. Thinking blocks are bound to the conversation prefix. Pydantic AI
2.66's profile covers these settings and native JSON schema output, so
structured results use `output_config.format` instead of an output tool.
Catalogue defaults
request summarised thinking. Refusals have no server-side fallback.

Haiku 5.5 is the Anthropic **Light** default and the Anthropic default for
native web search, web fetch, and classification. These helpers send the
basic `web_search_20250305` and `web_fetch_20250910` tools because the profile
override leaves dynamic filtering off. Claude Haiku 4.5 remains in the
catalogue.

### Claude Sonnet 5.5 and GPT-6.1 Sol

The following specifications come from the providers' documentation, checked
on 29 September 2026. Token prices use the same units as the table below:

| Model and API ID | Context / maximum output | Input / cache read / cache write / output | Knowledge cutoff |
| --- | --- | --- | --- |
| [Claude Sonnet 5.5](https://platform.claude.com/docs/en/models/sonnet-5-5/overview), `claude-sonnet-5-5` | 1,000,000 / 128,000 | $2 / $0.10 / $2.50 / $10 | June 2026 |
| [GPT-6.1 Sol](https://developers.openai.com/api/docs/models/gpt-6.1-sol), `gpt-6.1-sol` | 1,050,000 / 128,000 | $2 / $0.10 / $2.50 / $10 | 30 April 2026 |

Both accept text and images, return text, and support streaming, tools, and
structured output. Sonnet 5.5 uses the same Vertex ID as its API ID. Sonnet
5.5 cache reads cost $0.20 until Anthropic cut them to $0.10 on 7 October 2026.

Sonnet 5.5 shares Opus 5.5's request restrictions: adaptive thinking only,
no forced tool choice, and thinking blocks bound to the model and
conversation. Pydantic AI's profiles for both models carry these
restrictions and select native structured output, so a structured result
never forces a tool call that would suppress thinking.
Catalogue defaults request summarised thinking, because Sonnet 5.5 returns
text between tool calls as thinking blocks that are empty by default.

GPT-6.1 Sol accepts `low`, `medium` (default), `high`, `xhigh`, and `max`
reasoning efforts; it rejects `none` and `minimal`. Pydantic AI's 6.1 profile
keeps reasoning always on. The UI's disabled-thinking and `minimal`
preferences both send `low`.

The catalogue no longer lists GPT-5.4, GPT-5.5, GPT-5.6, Claude Opus 4.6 to
4.8, or Claude Sonnet 4.6. Their price rows remain so past usage keeps its
estimates. Agents saved with a removed model fail model resolution until an
operator selects a listed model.

### GPT-6 Sol, GPT-6 Luna, and Claude Opus 5.5

The catalogue exposes these models through the existing agent model selector.
The following specifications come from the providers' documentation, checked
on 22 September 2026. Token prices are USD per million tokens for standard
processing, before regional premiums:

| Model and API ID | Context / maximum output | Input / cache read / cache write / output | Knowledge cutoff |
| --- | --- | --- | --- |
| [GPT-6 Sol](https://developers.openai.com/api/docs/models/gpt-6-sol), `gpt-6-sol` | 1,050,000 / 128,000 | $2 / $0.20 / $2.50 / $10 | 20 April 2026 |
| [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna), `gpt-6-luna` | 1,050,000 / 128,000 | $0.10 / $0.01 / $0.125 / $0.50 | 18 May 2026 |
| [Claude Opus 5.5](https://platform.claude.com/docs/en/models/opus-5-5/overview), `claude-opus-5-5` | 1,000,000 / 128,000 | $4 / $0.20 / $5 / $20 | June 2026 |

All three accept text and images, return text, and support streaming, tools,
and structured output. Sol targets demanding coding and agent work; Luna
targets focused, high-volume tasks. Both accept up to 922,000 input tokens.
Their reasoning efforts are `none`, `low`, `medium` (default), `high`, `xhigh`,
and `max`. Praxis uses Responses, which supports reasoning with tools.
Chat Completions permits their function calls only with reasoning disabled.
The SDK maps the UI's `minimal` effort to `low` and removes incompatible
sampling settings while reasoning is active.

For both OpenAI models, prompts above 272,000 input tokens double input and
cache rates and multiply output rates by 1.5 for the entire request. Batch
and Flex halve standard rates; Fast doubles them. Regional processing adds
10%, and EU data residency requires Standard processing. For data residency,
create the OpenAI project in its region and set `OPENAI_BASE_URL` to the
regional host, such as `https://eu.api.openai.com/v1`. Estimates apply the
longer-prompt rate per request and halve batch rows. They add the 10%
regional premium to models released on or after 5 March 2026, including GPT
Image, but not to `whisper-1` or `text-embedding-3`, as OpenAI's pricing page
says. Flex, Fast, and Priority rates are pending.

Opus 5.5 uses adaptive thinking with `medium` default effort. Its five-minute
cache writes cost $5; one-hour writes cost $8. Cache reads cost 5% of base input.
Its ID has no date suffix, including on Google Cloud. Use an enabled Model
Garden model with `ANTHROPIC_VERTEX_LOCATION=global`, `us`, or `eu` and the
configured project. Regional availability and account access require provider
verification; catalogue visibility alone does not prove access.

Pydantic AI profiles cover Sol, Luna, and Opus without local overrides,
including Opus's always-on adaptive thinking, disabled forced tool choice,
native structured output, and thinking-block recovery.

The [Opus migration guide](https://platform.claude.com/docs/en/models/opus-5-5/migration-guide)
documents its request restrictions. The model factory reads the model profile
and rejects explicit disabled or budget-based thinking before any request. The UI's disabled-thinking preference only applies where a
provider supports it, so Opus continues thinking. Catalogue defaults request
summarised thinking so progress text remains visible. Thinking blocks retain
their signatures through tool results; after a prefix-binding rejection, the
SDK retries once with its documented stale-block recovery and emits a warning.
Explicit forced tool choice fails locally. Provider computer-use tools remain
outside Praxis's governed tool catalogue.

The provider type defaults are GPT-6.3 Astra for OpenAI **Max**, GPT-6.2 Sol for
OpenAI **Powerful**, Luna for OpenAI **Standard**, Opus 5.6 for Anthropic
**Powerful**, and Sonnet 5.6 for Anthropic **Standard**. OpenAI has no **Light**
model. Existing saved agent model selections remain explicit. GPT-6 Luna is also
the default for unpinned agents, conversation names, history summaries, learning
from conversations, Knowledge Base annotations, native classification, and the
OpenAI web-search fallback. Environment overrides take precedence. Restart API
and worker processes after updating local settings, or follow the deployment
runbook for a deployed environment.

### Google Vertex and Anthropic Vertex

Google Vertex model and embedding calls share a
process-owned Google client per project, location, and retry policy.
`GOOGLE_VERTEX_LOCATION=auto` uses catalogue defaults: Gemini Helium uses
`global`, every other catalogued Gemini chat model uses `eu`, and embeddings
retain `global`. An explicit location hides the Gemini models it doesn't serve. Explicit locations must appear in the Gemini model's supported
locations. Clients use the SDK's multi-region hostname for `eu` and `us`.
The image-only `gemini-nano-banana-3` and `gemini-nano-banana-2.1` models use
`global` for `auto` and accept explicit `global`. Their location validation lives
in the Vertex client module without adding it to ordinary agent choices.
Image availability and execution both reject unsupported locations before
client construction. A direct Google API key does not override Vertex routing.
Existing explicit `global` settings remain global; select `auto` to adopt
the catalogue defaults. `ANTHROPIC_VERTEX_AI`
selects a process-owned `AsyncAnthropicVertex` client with Application
Default Credentials and `ANTHROPIC_VERTEX_LOCATION` (default `global`). Both
use `GOOGLE_VERTEX_PROJECT`, falling back to `GCP_PROJECT_ID`. Vertex model
IDs come from the catalogue's `vertex_model`; entries without one stay
unavailable. Every API, worker, and eval process calls `close_vertex_clients`
during shutdown. That shutdown also closes and clears the shared provider
HTTP client, including processes that only use direct providers. Repeated
shutdown does not create clients; subsequent acquisition creates an open
client. `AGENT_PROMPT_CACHE_ENABLED` sets Pydantic AI's unified `cache`
setting, which caches instructions, tool definitions, and the conversation on
Claude and on GPT-5.6 and later. Gemini caches implicitly and ignores it. An
agent's own `cache` or provider cache settings take precedence. The start of
each request stays the same for the whole conversation, so a turn reuses the
cache and Claude accepts its earlier reasoning. Every model gets Pydantic AI's
`framing_announcement: always`, so the note explaining the `<system>` tag is in
the system prompt from the first request. With the default, it would arrive
only after a skill load, tool retry, or summary and change the prompt. The
current time isn't part of the system prompt. It's an instruction, to the
minute, that adds each change to the conversation (`on_change="append"` in
`runtime/prompt.py`). Catalogue
attribution remains unchanged across transports. Each Claude model requires Model Garden
enablement and a supported location.

### Vertex model lists

Google Cloud projects enable Claude and partner models one at a time, and a
project can be restricted to a subset. The catalogue lists every model Praxis
supports. Each deployment lists the models its Vertex project can use:

```bash
ANTHROPIC_VERTEX_AI=true
ANTHROPIC_VERTEX_MODELS='["claude-haiku-5-5"]'
VERTEX_PARTNER_MODELS_ENABLED=true
VERTEX_PARTNER_MODELS='["mistral:mistral-small-2503"]'
```

`ANTHROPIC_VERTEX_MODELS` holds Anthropic catalogue model IDs.
`VERTEX_PARTNER_MODELS` holds provider-qualified catalogue aliases. Settings
reject either switch without its list. Startup, catalogue reads, and
resolution reject unknown or retired entries. The Anthropic list applies only
while `ANTHROPIC_VERTEX_AI` is true; direct Anthropic keys expose the whole
catalogue.

`is_vertex_model_enabled` in `utils.py` applies the lists. The model picker,
workspace defaults, and sub-agent tier choices omit unlisted models. A saved
agent or settings default that names one fails resolution with a
configuration error rather than a provider request. A partner provider counts
as configured only when one of its models is listed. Native search, fetch, and
classification offer a provider only when its default helper model is
available, through `has_available_helper_model` in `resolution.py`. All
three Anthropic helpers use Haiku 5.5, so a deployment that lists only Haiku
5.5 keeps them. Anthropic web fetch remains unavailable on Vertex.

### Vertex partner models

Partner models use locked, off-loop ADC loading and refresh.
`VERTEX_PARTNER_MODELS_ENABLED` gates construction, and
`VERTEX_PARTNER_MODELS` selects the enabled models. Resolution carries
immutable transport, project, model ID, and location into the factory.
Meta Llama 4 defaults to `us-east5` and Grok to `global`, using Chat
Completions. Both Llama models default to 8,192 output tokens because Vertex
rejects requests that omit an output limit. Llama schemas move dictionary-value
constraints into descriptions because Vertex rejects schema-valued
`additionalProperties`; local Pydantic validation retains those constraints.
Muse Ember 1.1 uses Meta's publisher Responses API on `global`, with no
output-limit default and Pydantic AI's Responses model.
Prefer European partner endpoints where supported. Meta Llama 4, Muse Ember
1.1, and Grok have no supported European regional endpoint.
Grok 4.7 is the xAI **Powerful** default where a deployment lists it, ahead of
Grok 4.20 (Reasoning). It accepts text and images, supports function calls and
structured output, and reasons without an effort setting. Its
[Google Cloud card](https://docs.cloud.google.com/gemini/platform/models/partner-models/grok/grok-4-7)
gives no context size, so the catalogue uses the 500,000 tokens that
[xAI documents](https://docs.grok.com/docs/models). Vertex also serves it from
the `us` multi-region, which Praxis doesn't support yet. The card and prices
were checked on 24 December 2026. The card names only the Responses API, so
Chat Completions and live access remain unverified for Grok 4.7.
Mistral Small defaults to `europe-west4` and uses the publisher
`rawPredict`/`streamRawPredict` API, with endpoint-bound HTTP clients and
the existing Pydantic AI chat model. Its profile sends `max_tokens`.
`VERTEX_PARTNER_MODEL_LOCATIONS` accepts a JSON object of catalogue alias to
supported region. Settings validate the shape; shared model validation
checks aliases and regions at startup, catalogue reads, and resolution.
The removed `VERTEX_PARTNER_LOCATION` setting fails with migration guidance.
Partner models retain maker/alias usage attribution and do not join native
helper provider sets. Shared Vertex shutdown closes all partner clients.

## Add or retire a model

Complete this process in the same change as the catalogue update. Provider
documentation and a catalogue entry alone do not establish live access.

### Add a model

To add a selectable model, complete these steps:

1. Verify the exact API ID, capabilities, context and output limits, thinking
   restrictions, pricing dates, and transport availability in official provider
   documentation. Record source links and the verification date in this guide.
2. In `services/agents/models/registry.py`, add the model's metadata. Catalogue
   order determines the first available model for each provider and model type.
   For Vertex, verify the transport ID, default location, supported locations,
   project access, and Model Garden enablement. Deployments opt in by adding
   the model to `ANTHROPIC_VERTEX_MODELS` or `VERTEX_PARTNER_MODELS`.
3. Check the installed SDK's model profile and request handling. Add a focused
   override only for missing behaviour, including thinking and tool restrictions.
   Preserve credential resolution, routing validation, and retry ownership.
4. In `services/ai_usage/pricing.py`, add effective-dated prices. Read the
   [AI usage reference](ai-usage.md) before changing estimates.
5. Review defaults in `core/settings/`, native helper tools, workspace settings,
   deployment examples, and local setup. Change only the intended defaults.
   Check helper eligibility separately from ordinary agent capabilities.
6. Update affected provider-boundary tests, catalogue fixtures, and owning
   documentation. If tool guidance changes, update the corresponding internal
   skill under `services/agents/runtime/internal_skills/`.
7. Run focused model resolution, factory, helper, and usage tests as applicable,
   backend lint and formatting, and affected frontend checks. Qualify live access
   separately with authorised credentials. Document unverified capabilities as
   pending.

### Retire a model

To remove a selectable model, complete these steps:

1. Verify the provider notice and choose an available replacement. Compare
   transport regions, capabilities, pricing, and saved model settings with the
   replacement. Use the addition process first if it is absent from the catalogue.
2. Search the repository for the retired API ID, catalogue alias, transport ID,
   and display name. Remove the catalogue entry and update every affected
   code-owned default, example, and active test fixture.
3. Add a `core` Alembic data migration for saved agents and workspace defaults.
   Include inactive, built-in, and deleted agents so reactivation remains usable.
   Account for inherited providers and settings that the replacement rejects.
   Review other saved configuration, such as workspace classifier overrides,
   when the retired model is eligible there.
4. Keep migration writes restricted to the retired provider/model selections.
   Use the maintenance connection across workspaces and preserve row-level
   security. Leave historical runs, messages, audit records, and usage unchanged.
5. State the downgrade behaviour explicitly. Do not map every replacement
   selection back to a retired model because some agents selected it directly.
6. Retain historical pricing rows. Update this guide, affected helper references,
   and internal skills whose flow changes. Document required environment override
   changes and the replacement mapping.
7. Verify affected rows move to the replacement and unrelated selections remain
   unchanged. Check migration repeatability and downgrade behaviour, run focused
   provider tests, and run Alembic drift checks against the migrated database.
8. Apply migrations before restarting the API and worker with the updated
   catalogue. Update explicit deployment overrides during the same rollout.

## Retry ownership

Provider HTTP retries have one owner. The shared transport bounds actual
attempts with `LLM_HTTP_RETRY_MAX_ATTEMPTS`, including the first request.
Anthropic, OpenAI, Azure, and partner SDK retries are disabled. Direct Gemini
uses one SDK attempt over that transport; Google Vertex retains its
SDK-owned retry policy. Backoff and `Retry-After` waits remain bounded by
the configured wait limits. Exhausted HTTP responses reach the SDK intact,
including their status and body; connection failures remain connection
failures. Run failures map Pydantic AI's provider error categories to safe
codes, without provider bodies or project details: `model_rate_limited`,
`model_quota_exceeded`, `model_context_window_exceeded`, `model_access_denied`,
`model_not_found`, and `model_unavailable` for overload and server errors.
Provider safety filters map to `model_content_blocked`, covering Pydantic AI's
`ContentFilterError` and OpenAI's in-stream `invalid_prompt` code, which
Pydantic AI leaves uncategorised. Only rate limits tell the user to try again
later. The shared transport pools
up to 1,000 connections, 100 kept alive, matching the provider SDKs.

The API locks Pydantic AI, slim, evals, and graph to 2.84.0, with OpenAI
3.72.0, Anthropic 2.25.0, and Google Gen AI 2.34.0. The manifest retains minimum
version ranges. The OpenAI SDK comes through Pydantic AI's `openai` extra
(`openai>=3.31.0`), which includes the Decisions API. It explicitly selects Pydantic AI's `retries` extra and
Tenacity because the transport imports their retry APIs. The `retries` extra
still depends on legacy HTTPX for upstream deprecated transports, so that
package remains a transitive runtime dependency. Application provider clients
have no legacy HTTPX exception. Framework tests can retain legacy HTTPX where
required. Monty is pinned to 1.7.0.

The [2.67 release](https://github.com/pydantic/pydantic-ai/releases/tag/v2.67.0)
adds native Fable 5.2 and Gemini 4 Carbon profiles. Native web and image
helpers keep using capability arguments, which remain supported as provider-specific native-tool
fields move to `provider_settings`. Structured output cut off at `max_tokens`
and failing validation raises `UnexpectedModelBehavior` immediately instead
of retrying the same token limit. The runtime uses its existing failure path.

The local retry wrapper remains necessary to return an exhausted response
with its unread body intact. SDKs translate that final response into their
provider error types. Do not replace it with SDK defaults or add a second
retry owner. Rerun adapter request-count tests for future SDK upgrades.

A batch create (`POST` to a path ending `/batches` or
`:batchGenerateContent`) is retried only when the connection failed. After
an error response or a timeout the provider may already have created the
batch, so a retry could submit it twice.

## Batch requests

Background helpers that nobody waits for can use a provider's batch API at
half the standard token price. Today only learning from past conversations
does (`services/memories/dream/batch.py`). Batches go through Pydantic AI's
model-level `batch_encode`, `batch_create`, `batch_status`, `batch_results`,
`batch_cancel`, and `batch_decode` methods; Praxis has no batch client of its
own. A job stores the `Batch` handle, which holds no secrets, and checks it
from a later job, so no job waits on a provider. `model_request_batch` and
the `BatchModelRequests` capability wait in the process, or store a run's
message history, so they aren't used.

The model's `batch_max_requests` decides, not a setting. It reports whether
Pydantic AI can batch on that transport, which is narrower than whether the
provider offers batch processing:

| Transport | Batched through Pydantic AI 2.80 |
| --- | --- |
| OpenAI direct (`OpenAIResponsesModel`) | Yes: 50,000 requests or 200 MB a batch; output kept 30 days |
| Anthropic direct | Yes: 100,000 requests or 256 MB; results kept 29 days from creation |
| Gemini API direct | Yes: 2 GB input file; results kept 6 weeks |
| Gemini on Vertex | No. Vertex batch prediction exists but reads from and writes to Cloud Storage or BigQuery, which Pydantic AI doesn't drive |
| Claude on Vertex | No. Vertex offers Claude batch prediction the same way; Pydantic AI serves Message Batches only through the Claude API |
| Azure OpenAI | No. Azure's Batch API needs a separate batch deployment; Pydantic AI turns batching off for Azure clients |
| Vertex partner models, OpenAI and Gemini Decisions | No |

On the transports marked No, the provider's batch discount is out of reach
until Pydantic AI supports it, because Praxis doesn't add its own batch client.

A request is built by running the same Pydantic AI helper agent against a
wrapper model that stops at its first request, so a batch request matches
the direct call, including structured output. With output mode `auto`, OpenAI
and Gemini receive an output tool and Claude receives native JSON-schema
output. Decoding reads only the request's settings and output parameters, so
the caller rebuilds one request from the output type and never stores the
prompt. Usage rows carry `details.processing = 'batch'`, which the usage
estimate prices at half the standard rate (see
[AI usage](ai-usage.md)).

Batch content stays in the customer's provider account after the job. Pydantic
AI deletes an OpenAI or Gemini input file only from the process that uploaded
it, and a dream collects its batch from a later job, usually in another
process. So the input file, which holds the framed transcripts, and the
results stay until the provider expires them: about 30 days on OpenAI, 6 weeks
on Gemini, and 29 days on Anthropic. Deleting a conversation in Praxis
doesn't remove those copies.

Anthropic requests without `max_tokens` ask for the model's maximum output.
When that exceeds the SDK's non-streaming limit, Pydantic AI streams the
request behind the scenes, so non-streaming helper calls to Claude 5.5
models stream on the wire. Offline tests that mock JSON message bodies set
`max_tokens` to keep the non-streaming path.

## Content-filter failures

Azure Chat Completions uses the shared OpenAI adapter. Pydantic AI 2.66 raises
`ContentFilterError` for an HTTP 400 `content_filter` response, streamed or
not. Praxis settles the run as failed with its generic safe error, without
exposing the provider body or retrying the action.

## Frontend provider labels

Agent provider labels read the catalogue transport and append "via Google Cloud"
for `google-cloud`. Keep transport labels derived from the catalogue; the
classifier provider set is unchanged.
