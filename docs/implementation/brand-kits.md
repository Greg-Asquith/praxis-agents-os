<!-- docs/implementation/brand-kits.md -->

# Brand Kits

Read this before changing Brand Kits, the master kit, or their routes. Backend
paths are relative to `apps/api/`; web paths to `apps/web/`.

A Brand Kit holds one brand's colours, fonts, logos, voice, rules, and imagery
style. A workspace has any number of kits, one per brand it works for. The
deployment can also have one **master kit**: the brand of the company that runs
it. People manage kits in **Workspace Settings > Brand Kits**
(`/workspace-settings?tab=brand-kits`).

Agents use a conversation's confirmed kit through the `brand` prompt block and
two tools (see [The conversation's kit](#the-conversations-kit)). Creative tools
applying the kit by default and Office templates per kit are pending.

## Records

- `models/brand_kit.py`: `brand_kits` and `brand_kit_logos`, created in
  `core_0095`, with the extraction columns from `core_0096`. Pydantic models
  in `services/brand_kits/schemas.py` own the JSONB shapes of `colours`,
  `fonts`, `voice`, and `rules`, with hex validation and bounded text and list
  lengths.
- `status` is `draft` or `confirmed`. Only confirmed kits are meant for agents.
- Kit names are unique in a workspace, which holds up to 50 kits. There is no
  default kit.
- Each logo row pins a File revision. Editing the File later doesn't change the
  kit until someone picks **Use Latest** in the editor, which saves the logo
  without a revision so the service pins the newest one. A logo must be a PNG,
  JPEG, or WebP File owned by the kit's own workspace. SVG logos aren't
  accepted.
- `source_file_id` names the brand guide the kit was read from. When it's set
  or changed, it must be a PDF or PowerPoint File of the kit's own workspace,
  up to 50 MB, because moving a kit copies its guide. Deleting the File clears
  it; purging a logo File removes the logo from the kit.
- Deleting a kit leaves its logo and guide Files in place.
- `extraction_status` is `reading` while a model reads the kit's brand guide,
  `failed` with a plain `extraction_error` if it couldn't, and empty otherwise.
  `guide_logos` lists the logo versions the guide shows, each with a variant,
  shape, short description, and page. A colour's `estimated` flag marks a value
  the model read from a swatch rather than a printed hex or RGB value.

## Reading a brand guide

**Create From Brand Guide** takes a PDF or PowerPoint File, uploaded or picked
from Files, and a brand name. `POST /brand-kits/from-guide`
(`services/brand_kits/create_brand_kit_from_guide.py`) refuses, before it makes
a kit, a guide of another type, a PDF larger than the model can read, a
PowerPoint over 50 MB, and a deployment whose `BRAND_KIT_EXTRACTION_PROVIDER` and `BRAND_KIT_EXTRACTION_MODEL`
don't name an active vision model in the catalogue. It then creates a draft kit
with `extraction_status = 'reading'`, pointing at the guide, and queues a
`brand_kits.extract` job.

The job (`services/brand_kits/extract_brand_kit.py`) makes one model call
(`read_brand_guide.py`) with `output_type` set to `BrandGuideDraft`, the kit's
own validated shapes plus the guide's logo versions. It commits before the call,
so no database connection waits on the model.

- A PDF goes as native document input. How it travels depends on the provider:

  | Provider | Limit | Sent as |
  | --- | --- | --- |
  | OpenAI | 50 MB | Inline up to `MAX_MULTIMODAL_DOCUMENT_BYTES`; above that, a signed download URL that lasts 15 minutes. Local file storage always sends inline. |
  | Gemini on Vertex | 50 MB | A `gs://` URI (`StorageProvider.model_input_uri`) |
  | Gemini API | 50 MB | Inline. One 50 MB guide adds about 250 MiB to the API's memory. |
  | Others | `MAX_MULTIMODAL_DOCUMENT_BYTES` | Inline |

- A PowerPoint goes as its extracted text in one untrusted frame, so colours it
  shows only as swatches are missing. A PDF of the deck gives better colours.
- The instructions and framing live in `prompts.py`. They treat the guide as
  untrusted data, channel (w) in the
  [threat model](../architecture/threat-model.md), and ask for printed hex
  values, exact RGB conversions, and `estimated` on anything read from CMYK,
  Pantone, or a swatch.
- The job fills the draft only while the kit is still `reading`, so a repeated
  job, or one for a deleted kit, changes nothing. It tries twice; after the last
  failure the kit shows **Guide Not Read** with a plain reason, and the person
  can fill it in by hand or delete it.
- Usage records under `brand_kit_extraction`
  ([AI usage](ai-usage.md)).

While a kit is `reading`, it can't be edited, confirmed, or moved, because the
job replaces its draft. The list polls until reading ends. In the editor,
estimated colours show **Estimated** until someone changes the value, and each
logo version the guide shows without a matching logo in the kit is an empty
slot with **Add Logo**. Logos are never cut out of the guide; a person adds
them. Agents still see only confirmed kits. The master kit is set up by hand.

## The master kit

The master kit is a `brand_kits` row with `scope = 'platform'` and no
workspace. A partial unique index allows one. Its logos and guide are platform
Files; a logo must be published, and the kit pins its published revision.

Row-level security lets every workspace read the master kit and its logos once
the kit is `confirmed`, and no tenant session write them. Super admins manage it
through `GET`, `PUT`, and `DELETE /brand-kits/platform`, which run in a
maintenance session after `require_super_admin`, with an audit record that has
no workspace. `PUT` replaces the whole kit and requires `status`, so a save that leaves it
out can't return a confirmed kit to draft and hide it from every workspace. Two
first saves at once: one creates the kit and the other gets a conflict. In the
web app, super admins see a
draft master kit and **Set Up Master Kit** on every workspace's Brand Kits tab;
everyone else sees the confirmed master kit, read-only, marked **Master**.

## The conversation's kit

`services/brand_kits/resolve_run_brand.py` picks a run's kit when the run
starts, among confirmed kits only (`choose_brand_kit` in `utils.py`):

1. the kit the agent recorded on the conversation with `use_brand_kit`, after
   the person said which brand, or for a scheduled run, the kit its schedule
   names;
2. otherwise, when the workspace has no confirmed kits of its own, the
   confirmed master kit;
3. otherwise, the workspace's only confirmed kit;
4. otherwise none. In a person's conversation the agent asks which brand
   before its first creative step; a scheduled, event, or delegated run works
   without a brand and says so in its result, because it has nobody to ask.

There's no Brand picker in the conversation: the agent asks only when it needs
a brand, and a person who wants another brand, or none, says so.
`conversations.brand_kit_id` and `conversations.no_brand` hold what
`use_brand_kit` recorded (`core_0097`); with neither set, the run chooses
automatically. The schedule form has a **Brand** field, because nobody is
there to ask during a scheduled run. `agent_schedules.brand_kit_id` holds a
schedule's kit, and leaving it empty uses steps 2 to 4. A kit that is deleted,
moved, or no longer confirmed falls back to the automatic choice. Moving a kit
clears it from the old workspace's conversations and schedules. Delegated runs
use the choice of the run they started from, and can't change it:
`use_brand_kit` refuses in a delegated run and tells the agent to work with the
brand it was given.

The `brand` prompt block (`prompt_block.py`) comes after `active_context`,
with a budget of 1,500 characters (`BRAND_PROMPT_BUDGET`). For a kit it gives
the name, colours, fonts, logo File IDs with variant and shape, and voice; when
the agent must ask, it gives the instruction first and then the kit names,
master first. It's empty when the workspace has no confirmed kits.

`render_brand_block` keeps the block within the budget itself, so the prompt
assembler never cuts it. The kit's sections share the space left after the
opening instruction evenly, and a section or kit list that doesn't fit ends
with how many items are left out and a pointer to `get_brand_kit`. Whitespace
and line breaks in a kit's own text are collapsed to single spaces, so a name
or a word list can't add lines or headings to the system prompt.

The block is the same from turn to turn while the choice, the kit's content,
the master kit's pinned logos, and the workspace's list of confirmed kits stay
the same. A change to any of them changes the block, and the next turn's
prompt cache misses from there.

Two auto-mounted tools, both deferred:

- `get_brand_kit` returns a confirmed kit in full, including rules and imagery,
  and lists every kit the workspace can use. Without `kit_id` it returns the
  conversation's kit. Its `mode` says where the conversation stands, whichever
  kit was asked for: `kit` when it uses one, `ask` when the person must choose,
  `none` when they chose no brand, `unattended` when nobody chose and nobody is
  there to ask, and `null` when the workspace has no confirmed kit to use.
- `use_brand_kit` records a kit, or `null` for no brand, on the conversation
  without approval, because it changes only what the agent uses. It returns the
  kit in full, so the rest of the turn can use it before the next turn's prompt
  shows it.

Both tools have their own card in the conversation. It shows what the agent
will follow: a strip of the kit's colours, the colours by role with repeated
hex values merged, heading and body fonts, tone, words to use and avoid, rules,
imagery, and logos, with a link to Brand Kits. Colours reach agents without
their `estimated` flag.

### Master kit logos in a workspace

Creative tools take only the workspace's own image Files. The first time a run
in a workspace uses the master kit, `load_agent_brand_kit.py` copies each logo's
pinned revision into a workspace **Brand Kits** File folder and records it in
`brand_kit_logo_copies`, keyed by workspace and source revision. Later runs use
the copy. When a super admin pins a new revision, the next use copies it. If a
person deletes a copy, the next use makes a new one. A logo that can't be
copied is left out of that run's kit; the run goes on.

Known limit: two runs copying the same logo at once can leave one unreferenced
storage object.

## Routes and roles

| Route | Who |
| --- | --- |
| `GET /brand-kits/`, `GET /brand-kits/{id}` | Any member. The list also returns the confirmed master kit. |
| `POST /brand-kits/`, `POST /brand-kits/from-guide`, `PATCH` and `DELETE /brand-kits/{id}` | Owners, admins, and members. |
| `POST /brand-kits/{id}/move` | An owner or admin of both workspaces. |
| `/brand-kits/platform` | Super admins. |

Every route that writes records an audit event with resource type `brand_kit`.
Creating a kit from a guide records its creation; the job that fills the draft
records usage, not an audit event.

## Moving a kit

**Move to Workspace** checks both memberships, locked, in a maintenance session,
because a tenant session sees one workspace at a time. In one transaction it
copies the pinned logo revisions and the guide's current revision into the
target workspace as new Files, re-points the kit at the copies, changes the
kit's workspace, and records an audit event in both workspaces. The originals
stay as ordinary Files in the old workspace. A logo whose File was deleted is
dropped from the kit instead of copied. The move is refused when the target
workspace already uses the kit's name or already holds 50 kits.

The name and the limit are checked twice: once before the copies, so a move
that can't land copies nothing, and again after them under the target
workspace's lock. Creating a kit takes the same lock, `FOR NO KEY UPDATE` on
the workspace row, which makes creates and moves into one workspace wait in
turn without blocking other inserts that reference the workspace. A rename in
the target workspace doesn't take the lock, so a name taken that way is caught
at the unique constraint and returned as the same conflict.

Known limit: the copies' storage objects are written before the transaction
commits, so a failed commit can leave unreferenced objects in the target
workspace's storage.

## Tests

- `tests/security/test_workspace_rls.py`: workspace isolation for the kit,
  logo, and logo copy tables, and the master kit's read-only, confirmed-only
  visibility.
- `tests/services/brand_kits/`: the editor role on every write, logo ownership
  and type, the guide's type, revision pinning, moving, and reading a guide:
  the draft and its usage, the PowerPoint text's untrusted frame, refusals
  before any call, no confirming while reading, and a kit left editable when
  its guide can't be read.
- `tests/services/brand_kits/test_conversation_brand_kits.py`: the choice
  order, asking with the master listed and drafts hidden, a delegated run not
  asking, a choice holding for later turns, the kits a schedule can name, the
  `brand` block keeping its instruction within the budget, and master logos
  copied once per revision.
- `tests/services/brand_kits/test_brand_kit_tools.py`: `use_brand_kit`
  recording only a confirmed kit of the workspace or no brand, `get_brand_kit`
  reporting `mode`, and the refusal in a delegated run.
- `evals/brand_guide_reading.py`: the opt-in live injection case.
- `tests/routes/brand_kits/`: the super admin gate on the master kit.
