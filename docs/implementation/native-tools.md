# Provider-native helper tools

Read this before changing native web search, page questions, classification,
or image generation. Backend paths are relative to
`apps/api/services/agents/runtime/tools/`.

## Web search

Selecting Google without a model override uses Google's Standard default for
`web_search` and `ask_url`: `gemini-helium`, or `gemini-4-hydrogen` where Vertex
routes Gemini to the EU (see [Gemini Helium](model-providers.md#gemini-helium)).
Selecting OpenAI uses `gpt-6-luna`. Omitting both provider and
model retains the eligible agent model.
Search results include the executed query, answer, and provider sources in the
model-visible tool return, including queries edited during approval. Tool
guidance tells the agent to resolve relative dates against the conversation
date and answer once the evidence is sufficient. This guidance does not enforce
a hard limit on repeated searches.

## Page questions

`ask_url` answers a question about one page through a helper model's native
web fetch. `fetch_url` returns a page's content, `check_urls` checks many
URLs' status and redirects, and `inspect_page` returns structured facts about
a page, sitemap, or `robots.txt`, all on Praxis infrastructure with no helper
model. Where the deploy has a PageSpeed key, `measure_page_speed` scores page
speed with Google PageSpeed Insights. For these tools, the shared settings, and saving fetched pages, see
[Web tools](web-tools.md).

## Code and Office files

No helper provider runs code. Agents run code with `run_code` (Code Mode,
see [Code Mode](code-mode.md)) and work with Office files, CSV, and saved
results through the [document tools](document-tools.md).

The registered GPT-6.1 Sol, GPT-6 Sol, GPT-6 Luna, Claude Opus 5.6 and 5.5,
and Claude Sonnet 5.6 and 5.5 models can use the existing eligible helper paths. Live
capability probes for these model versions remain pending. Earlier model probe
results do not qualify these versions.

## Classification and workspace tools

The OpenAI classification default and provider fallback use `gpt-6-luna`.
The Google default is `gemini-decision-2` through the Gemini Decisions API, on
the Gemini API and Vertex. An explicit classifier model or environment override
takes precedence. On a Vertex location that doesn't serve Decisions, a saved
`gemini-decision-2` selection returns a model-visible retry.

The following contracts apply in this area:

- Native batch classification uses the code-eligible `classify` helper-tool
  path for OpenAI, Anthropic, and Google. It always uses a configured cheap
  helper independently from the calling agent, accepts up to 500 items per
  tool call, and processes them sequentially in batches of at most 100. It
  meters one ledger row per helper invocation, frames items as untrusted data,
  and accepts only ordered labels from the caller's closed set. Public results
  pair each label with the exact server-copied input `value`; the helper never
  authors that free-text field. Keep its public item, label, instruction, and
  helper-step bounds settings-owned; the internal 100-item batch size stays a
  runtime constant. Adding helper-authored rationale or confidence output
  reopens the trust decision.
- Classification on `gemini-decision-2` sends each batch as one Decisions
  request. The escaped item prompt is the shared input, billed once. Each item
  gets one `choice` question whose options are the closed labels and whose
  instructions name only the item's index, so item text never reaches question
  instructions. Pydantic AI's `GoogleDecisionsModel` rejects answers outside
  the labels. Decisions-only models are listed separately from the agent
  catalogue (`decision_models` in the model catalogue response), so classifier
  pickers and saved classifier overrides can select them but agents cannot.
- Workspace classifiers are the first producer of generic workspace-defined
  runtime tools. Active rows are loaded for each run and synthesised as
  `classifier_{name}(items)` definitions without mutating the process-global
  registry; the ad-hoc `classify(items, labels, instructions, ...)` tool remains
  available independently. A future family adds its own table/CRUD surface and
  producer, reserves a unique prefix in `workspace_tools.py`, and contributes
  one call to the aggregation loader. Workspace-defined names are unavailable
  through the static tool-availability route, accept no per-call override of
  stored configuration, and row changes take effect when the next run loads
  definitions.

## Image generation and editing

### Media model catalogue

`generate_image`, `edit_image`, `generate_video`, and `edit_video` take an
optional `model`:
an ID from the media catalogue, `apps/api/services/media/models.toml`. Each
entry records the model's tasks, limits (aspect ratios, source images,
durations, resolutions, a prompt length where the model takes less than
the tool, and for edits the uploaded clip's length and frame rate and the
guide images it takes), routes, upstream lab,
processing location, a one-line `strengths`, and whether the vendor
indemnifies output. Each route names the provider's own model ID, per task
where it differs, and an estimated price per image or per second, optionally
by output resolution, plus, for a video model that edits, a price a second
for the input clip (`usd_per_input_second`, or
`usd_per_input_second_by_resolution` where it varies), or an edit's whole price a
second by resolution where the route prices edits apart from generation
(`usd_per_edit_second_by_resolution`). A Runway route also maps each
of the model's aspect ratios to Runway's pixel size (`ratios`; for video,
`ratios_by_resolution`, since the pixel size also sets the resolution) and
can fix request settings its price assumes (`parameters`, such as
Ideogram's quality). Adding or
retiring a model is an edit to the file. `services/media/catalogue.py` loads
and validates it once per process, so an unknown task, a missing price, a
duplicate ID or route, a video route without a price for each resolution it
lists, a Runway route without a size for each aspect ratio (and, for video,
each resolution), or a `DEFAULT_IMAGE_GENERATION_MODEL` or `DEFAULT_VIDEO_GENERATION_MODEL`
that can't do its task fails startup.

| ID | Route and provider model | Estimate | Processed |
| --- | --- | --- | --- |
| `nano-banana-3` | `google`: `gemini-nano-banana-3` | $0.034 per 1K image, $0.05 at 2K, $0.11 at 4K, $0.34 at 8K (billed by token) | Globally |
| `nano-banana-2.1` | `google`: `gemini-nano-banana-2.1`; `runway`: `nano_banana_2.1` | $0.034 per 1K image on Google, $0.04 on Runway | Globally |
| `gpt-image-2.6` | `openai`: `gpt-image-2.6-flare`, `gpt-image-2.6-sunburst` for edits | About $0.043 per 1024 × 1024 output at medium quality | Globally |
| `gpt-image-2.5` | `openai`: `gpt-image-2.5-flare`, `gpt-image-2.5-sunburst` for edits | About $0.013 per 1024 × 1024 output at medium quality | Globally |
| `muse-image-2` | `meta`: `muse-image-2.0` | $0.01 per successful image (up to 10 reference images) | Globally |
| `seedream-5.5` | `runway`: `seedream5.5` | $0.02 per image at about 1K, plus $0.008 a source image | Globally (pending Runway's answer) |
| `gen-4-image` | `runway`: `gen4_image` | $0.05 per 720p image | Globally (pending Runway's answer) |
| `ideogram-4.5` | `runway`: `ideogram_4_5` | $0.08 per image at medium quality | Globally (pending Runway's answer) |
| `omni-1.2-flash` | `google`: `gemini-omni-1.2-flash` | $0.07 a second at 720p, $0.10 at 1080p, $0.21 at 4K, and $0.009 a second of input clip for an edit (billed by token) | Globally |
| `muse-video-2` | `meta`: `muse-video-2.0` | $0.08 a second at 720p, plus $0.08 a second of input video (4 to 30 seconds, native audio) | Globally |
| `kling-4` | `runway`: `kling_4` | $0.157 a second at 720p, $0.235 at 1080p, with sound; edits $0.188 a second at 720p and $0.282 at 1080p, input included | Globally (pending Runway's answer) |
| `kling-4.5` | `runway`: `kling_4_5` | $0.246 a second at 1080p, with sound | Globally (pending Runway's answer) |
| `seedance-2.6` | `runway`: `seedance2_6` | $0.32 a second at 720p, $0.72 at 1080p, $1.17 at 4K, plus $0.16, $0.36, or $0.61 a second of reference clip; edits $0.48 a second at 720p, $1.08 at 1080p, and $1.78 at 4K, input included | Globally (pending Runway's answer) |
| `seedance-2.5` | `runway`: `seedance2_5` | $0.30 a second at 720p, $0.68 at 1080p, $1.10 at 4K, plus $0.15, $0.34, or $0.57 a second of reference clip; edits $0.45 a second at 720p and $1.02 at 1080p, input included | Globally (pending Runway's answer) |
| `gen-4.5` | `runway`: `gen4.5` | $0.12 a second at 720p, silent | Globally (pending Runway's answer) |
| `aleph-2.0` | `runway`: `aleph2` | $0.28 a second of the edited clip, edits only | Globally (pending Runway's answer) |

A model is available when one of its routes is configured: Google and OpenAI
by their provider credentials, with Google on Vertex also needing a supported
location, Meta by `META_AI_API_KEY`, and Runway by `RUNWAY_API_KEY`. Runway
serves images, video generation, and video editing. Meta serves `muse-image-2`
through its OpenAI-compatible Images API, sharing metering, errors, and decoding
with OpenAI in `runtime/tools/native/images_api.py`, and `muse-video-2` through
its [video API](video-tools.md#muse-video-2). Replicate routes are never
available until its backend lands. When two configured routes serve one model, the
cheaper one is used, and equal prices go to the earlier route in
`MEDIA_ROUTE_PREFERENCE` (Google, OpenAI, Meta, Runway, Replicate). The tool schema
lists the models available at process start. A model that isn't in the
catalogue, doesn't list the task, or has no configured route is refused before
any provider call.

When `model` is omitted, the tool uses `DEFAULT_IMAGE_GENERATION_MODEL`
(`nano-banana-3` by default) if it's available, otherwise the first available
model in catalogue order. `generate_video` and `edit_video` do the same with
`DEFAULT_VIDEO_GENERATION_MODEL` (`omni-1.2-flash`, which also edits); see
[video tools](video-tools.md#generation). Routing between models is pending.

The approval card shows **Image Model** with the model that will run, filled
in by the tool's approval display arguments when the agent named none. Each
choice reads, for example, "Nano Banana 3 · About $0.03 per image ·
Processed globally", and changing it changes the cost shown. Generation's
**Aspect Ratio** choices follow the selected model. Usage rows keep the
route's provider and model and add `media_model` and `lab` to their details.

The catalogue price is an estimate for the card; the video cards also show
the call's estimated cost (see [video tools](video-tools.md#generation)), and
a test keeps a 10 second 720p Omni estimate within half a cent of the billed
token price. Usage reads price the calls
themselves in `services/ai_usage/pricing.py`: GPT Image by its text and
image tokens, Nano Banana 3 by its input, image, and thinking tokens, Nano
Banana 2.1 per image, and Runway by the charge it reports for
each task (see [AI usage](ai-usage.md)). Both GPT Image versions produce
raster images in Praxis.

### Providers

Native image generation uses the governed `generate_image` helper-tool path.
`NATIVE_IMAGE_GENERATION_MAX_STEPS` bounds the
Google helper run. The tool generates exactly one image, preserves provider-returned
PNG, WebP, or JPEG bytes in an audited workspace File, and defaults to
`auto`. `edit_image` uses the current revision of a workspace image with
OpenAI or Google and limits combined raw source bytes with
`NATIVE_IMAGE_EDITING_MAX_INPUT_BYTES` (64 MiB by default) and the model's
`max_input_images` (14 for Nano Banana, 1 for GPT Image). See
[Nano Banana 3](#nano-banana-3) for its sizes, backgrounds, masks, and the
tools that upscale an image or take one apart;
`generate_image_from_video` uses Nano Banana 3 and reads the video through the
shared video input (see [Video tools](video-tools.md#gemini-video-input)): by
`gs://` URI on Vertex with GCS storage, through a Files API upload on the
Gemini API, and otherwise inline up to `NATIVE_VIDEO_TO_IMAGE_MAX_INPUT_BYTES`
(18 MiB by default). It times out after `VIDEO_MODEL_TOOL_TIMEOUT_SECONDS`
(see [Long media calls](video-tools.md#long-media-calls)). Both input-media
tools preserve the source file and revision ids in their result and
generated-file audit evidence.

When OpenAI supplies the image fallback, generation uses `gpt-image-2.6-flare`
and edits use `gpt-image-2.6-sunburst`. An explicit GPT Image 2.5 selection
uses its corresponding Flare or Sunburst route. Both versions call the Images
API directly. The approved prompt reaches the API
unchanged, including whitespace, without a helper model or added instructions.
Requests and usage rows name the provider's image model; file-tool results
return the catalogue ID as `model`, the route as `model_provider`, and the
provider's model as `image_model`.

OpenAI retains its three aspect ratios (`1:1`, `2:3`, and `3:2`), automatic
size when omitted, PNG output, and single edit source. The shared provider
transport owns retries; SDK retries are disabled. Known moderation blocks
produce a prompt-revision outcome; other provider errors produce safe tool
failures. Cancellation propagates. Google retains its Pydantic AI helper.
OpenAI returned both 2.6 model IDs on 19 November 2026. Paid generation and
editing remain unverified. See the [image cost calculator](https://developers.openai.com/api/docs/guides/image-generation#calculating-costs) for the output estimates.

#### Runway

`RUNWAY_API_KEY` (a Runway key starts with `key_`; settings refuse any other
value) makes the catalogue's Runway routes available.
`services/media/runway.py` is a small REST client pinned to API version
`2024-11-06`, the only one Runway accepted on 2026-11-30. An image call
(`tools/native/runway_images.py`) submits one `/v1/text_to_image` task,
polls it every 5 seconds (Runway's minimum), and cancels it after 240
seconds. Source images go inline as data URIs up to Runway's 5 MB limit and
otherwise as an ephemeral upload named `input.<type>`, so nothing about the
workspace or File reaches Runway. Runway accepts PNG, JPEG, and WebP sources.
With no aspect ratio, an edit uses the model's size closest to the first
source image and a generation is square.

Runway's output links expire within two days, so the image is copied at
once. The client fetches it only over HTTPS from the output host Runway
documents (`dnznrvs05pmza.cloudfront.net`), without the API key, and stops
at `MAX_FILE_SIZE_IMAGE` while streaming. A moderation failure
(`SAFETY.*`, `INPUT_PREPROCESSING.SAFETY.*`) or Runway rejecting its own
output (`INTERNAL.BAD_OUTPUT.*`) asks the agent to revise the prompt; other
failures are safe tool failures. When the account's balance can't cover a
task, Runway answers the submit with a 400 whose `error` says "not enough
credits", even with credit left, because it sets aside credits for the
largest possible result first. Nothing runs or is charged. The tool fails
with `INSUFFICIENT_CREDITS`, which tells the agent to ask the person for an
admin to add credits, and not to retry or switch paid models without their
agreement. The video skill says the same. Runway still charges some refusals, so the
usage row takes whatever cost the task reports. The task ID is in the usage
row and the generated File's audit details as `provider_task_id`. Runway's
Model Router isn't used. A wait rides out up to five failed polls in a row,
since reads are free; after that it fails without cancelling the task and
tells the agent the request may still finish and be charged, so not to send
it again. A paid submit that fails after connecting, such as a read timeout,
says the request may have been accepted (`MAY_HAVE_BEEN_SENT`) instead of
asking for a retry. Runway's credits are read as a number, whole or
fractional. Video generation through Runway is described in
[video tools](video-tools.md#runway).

 rechecked
at 2.68 on 2026-11-17, with no Runway, Replicate, or video adapter) is not
used by these tools. Its OpenAI
adapter decodes every returned base64 image before application byte or count
checks. The retained OpenAI adapter checks encoded length before decoding
and records usage before validating outputs. The direct OpenAI and Google
adapters can raise for empty, malformed, or filtered outputs without exposing
returned usage to the invocation meter. Google therefore retains its metered
Agent helper for generation and editing. Its video helper also remains:
the direct API accepts image references, but rejects `BinaryContent` video
inputs before requesting the provider. Mocked contract tests cover direct
Google and Vertex image references separately. These results do not qualify
live provider availability.

Nano Banana 2.1 (`gemini-nano-banana-2.1`) generation and editing go through
the same provider factory as chat.
Vertex requires an explicit project
and Application Default Credentials. `GOOGLE_VERTEX_LOCATION=auto` retains
the image model's `global` default. Explicit `global` is supported.
Other locations, including `eu` and `us`, make Google image models
unavailable, and naming one is refused. No direct-API fallback occurs.
Vertex inline source images are limited to 7 MB each, in addition to the
combined workspace input limit. Convert GIF sources to PNG, JPEG, or WebP
before Vertex editing. These requirements follow the
[Google image model specification](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/nano-banana-2-1),
reviewed on 6 October 2026.

Pydantic AI 2.80 profiles this ID as an image model, with function tools and
structured output disabled, and limits the Gemini API to `minimal`, `medium`,
and `high` thinking. Thinking uses Google's default `medium` level. The helper retains the default 1K output resolution.
Live verification of Nano Banana 2.1 project access remains pending.

### Nano Banana 3

Google released Nano Banana 3 (`gemini-nano-banana-3`) on 8 December 2026. It
is the default image model, at the same token rates as Nano Banana 2.1, which
stays in the catalogue. Vertex serves it from `global` only. The details below
follow Google's
[model page](https://aistudio.google.com/docs/models/gemini-nano-banana-3) and
[image generation guide](https://ai.google.dev/gemini-api/docs/image-generation),
read on 8 December 2026.

Its catalogue route sets `interactions = true`, so Praxis calls it through
Google's Interactions API in
`services/agents/runtime/tools/native/google_images.py`, not the Pydantic AI
helper. Each call is one paid request with no retry, a 10 minute timeout, and
nothing stored on Google's side. The installed `google-genai` 2.34 drops
request fields it doesn't know, and Pydantic AI pins the SDK below the release
that has them, so the upscale task and mask annotations are merged into the
request body as sent.

| Capability | How an agent uses it |
| --- | --- |
| Output size | `size` on `generate_image` and `edit_image`: `1K` (default), `2K`, `4K`, or `8K` |
| Transparent background | `transparent_background` on `generate_image` and `edit_image` |
| Edit inside a mask | `mask_file_id` on `edit_image`: a black and white PNG the size of the first image; only the white area changes |
| Upscaling | `upscale_image`: one image to `2K`, `4K`, or `8K`, keeping its shape |
| Layers | `split_image_layers`: three to six transparent PNG Files, the filled-in background first, then each element back to front |
| Cut-outs | `cut_out_objects`: one transparent PNG File for each named object, up to 8 |
| Depth, surface, and object maps | `create_image_map`: one PNG map with the source's framing |
| Layered SVG | `generate_vector_image`: one editable SVG with named layers and live text, plus a PNG preview |
| Image from a video | `generate_image_from_video`, with the video sent by URI or inline |
| Wide and tall shapes | Aspect ratios `4:1`, `1:4`, `8:1`, and `1:8` |

The catalogue lists a model's `image_sizes`, `transparent_background`, and
`mask_edits` under its limits, and a route's `usd_per_image_by_size`. A size,
background, or mask the chosen model lacks is refused before any provider
call. The approval card's **Size** choices follow the selected model. The
tools in the table are available when a catalogue model lists their task, which
only Nano Banana 3 does.

`generate_vector_image` asks for Google's `svg_layering` task. Praxis cleans
the returned SVG before storing it and saves the PNG as a second File; see
[SVG Files](storage-and-files.md#svg-files). A response without an SVG saves
nothing.

Opaque images at 4K and 8K are requested as JPEG, and everything else as PNG.
`MAX_FILE_SIZE_IMAGE` (10 MB by default) still limits each saved File. An 8K
request is refused before the call unless that limit is at least 48 MiB, which
is an estimate of an 8K image's size and not a measured value. Layers and
cut-outs stop at 4K. Every layer and cut-out File records the source image's
file and revision in its audit event. If a later image in a set fails to
save, the earlier ones stay in Files.

The conversation shows layers as a stacked preview with a show or hide control
for each layer, and cut-outs as a grid, both on a check pattern that marks
transparent areas.

These parts are pending:

- A call against a real Google project. Mocked transport tests cover the
  request and response shapes only.
- The mask annotations, the upscale limits, the layered SVG request and
  response, video input, and the Vertex request path, which come from
  summaries of Google's pages and not from text read directly.
- The colours Google uses in depth, surface, and object maps. The tool asks
  for each map by name and stores what comes back.
- Search grounding and custom pixel sizes.
- A layered SVG made from an existing image.
- Batch pricing, which Praxis doesn't use.

Google image helpers do not regenerate an image after output validation fails.
Provider errors return safe tool failures, moderation refusals request a revised
prompt, and cancellation propagates. The invocation meter retains attempted
requests and available response tokens on failure. A successful provider response
does not establish a workspace File until storage succeeds.
Malformed JSON or invalid base64 can fail inside the Google SDK before it
exposes response usage. Those invocations retain the attempted request with
unavailable token counters. The helper does not replay them to recover usage.

### Image skill

The internal skill `runtime/internal_skills/image-creation-and-editing.md`
(**Image Creation & Editing**) holds the working rules: which tool returns
the kind of file a person needs, agreeing the brief, using a Brand Kit,
writing the prompt, editing with references and masks, layers and cut-outs,
size and upscaling, choosing a model, checking a result with `read_file`,
cost, untrusted content, and reporting. `generate_image` and `edit_image`
point to it, and tool descriptions carry the hard limits. A change to what an
agent can do with images updates the skill in the same change. Evals for the
skill are pending.

Offline adapter tests cover every native family by transport, including Google
Vertex credentials, regions, media, grounding, and response parsing. Anthropic
Vertex retains search and classification, while fetch remains excluded. Vertex partner models remain outside native helper provider sets.
Live qualification on the upgraded SDKs remains pending. Mocked adapter
responses do not establish project access.

## Classifier presentation and management

The following contracts apply in this area:

- Native classifier results use the dedicated compact classifier row: always
  show the server-retained classified `value` beside its closed-set assigned
  label, including replayed Code Mode children whose unrestricted arguments
  are intentionally not persisted. Also show label distribution plus
  provider/model details.
- Workspace classifiers are managed by workspace owners and admins from the
  Classifiers tab in Workspace Settings. Keep category and judging copy in
  operator language, place the helper-model override behind Advanced, and
  default it to Automatic. Classifier mutations invalidate the workspace
  classifier list and both workspace tool query families so agent settings and
  conversation presentations refresh without a reload. Saved changes apply to
  the next agent run.
