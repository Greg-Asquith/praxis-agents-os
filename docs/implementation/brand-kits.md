<!-- docs/implementation/brand-kits.md -->

# Brand Kits

Read this before changing Brand Kits, the master kit, or their routes. Backend
paths are relative to `apps/api/`; web paths to `apps/web/`.

A Brand Kit holds one brand's colours, fonts, logos, voice, rules, and imagery
style. A workspace has any number of kits, one per brand it works for. The
deployment can also have one **master kit**: the brand of the company that runs
it. People manage kits in **Workspace Settings > Brand Kits**
(`/workspace-settings?tab=brand-kits`).

Agents don't use kits yet. The conversation's kit, creative tool defaults, and
Office templates are pending in [plan 368](../plans/workspace/368-brand-kit.md).

## Records

- `models/brand_kit.py`: `brand_kits` and `brand_kit_logos`, created in
  `core_0095`, with the extraction columns from `core_0096`. Pydantic models in `services/brand_kits/schemas.py` own the JSONB
  shapes of `colours`, `fonts`, `voice`, and `rules`, with hex validation and
  bounded text and list lengths.
- `status` is `draft` or `confirmed`. Only confirmed kits are meant for agents.
- Kit names are unique in a workspace. There is no default kit.
- Each logo row pins a File revision. Editing the File later doesn't change the
  kit until someone picks **Use Latest** in the editor, which saves the logo
  without a revision so the service pins the newest one. A logo must be a PNG,
  JPEG, or WebP File owned by the kit's own workspace. Files can't be SVG.
- `source_file_id` names the brand guide the kit was read from. Deleting the
  File clears it; purging a logo File removes the logo from the kit.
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
a kit, a guide of another type, a PDF larger than the model can read, and a
deployment whose `BRAND_KIT_EXTRACTION_PROVIDER` and `BRAND_KIT_EXTRACTION_MODEL`
don't name an active vision model in the catalogue. It then creates a draft kit
with `extraction_status = 'reading'`, pointing at the guide, and queues a
`brand_kits.extract` job.

The job (`services/brand_kits/extract_brand_kit.py`) makes one model call
(`read_brand_guide.py`) with `output_type` set to `BrandGuideDraft`, the kit's
own validated shapes plus the guide's logo versions. It commits before the call,
so no database connection waits on the model.

- A PDF goes as native document input, up to 50 MB with OpenAI or the Gemini
  API, which both take a PDF that size inline. On Vertex Gemini it goes by
  `gs://` URI (`StorageProvider.model_input_uri`), also up to 50 MB, so a large
  guide doesn't travel inline. Other providers take it inline up to
  `MAX_MULTIMODAL_DOCUMENT_BYTES`.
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
no workspace. `PUT` replaces the whole kit. In the web app, super admins see a
draft master kit and **Set Up Master Kit** on every workspace's Brand Kits tab;
everyone else sees the confirmed master kit, read-only, marked **Master**.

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
stay as ordinary Files in the old workspace. A name already used in the target
workspace is refused.

Known limit: the copies' storage objects are written before the transaction
commits, so a failed commit can leave unreferenced objects in the target
workspace's storage.

## Tests

- `tests/security/test_workspace_rls.py`: workspace isolation for both tables,
  and the master kit's read-only, confirmed-only visibility.
- `tests/services/brand_kits/`: logo ownership and type, revision pinning,
  moving, and reading a guide: the draft and its usage, the PowerPoint text's
  untrusted frame, refusals before any call, and no confirming while reading.
- `evals/brand_guide_reading.py`: the opt-in live injection case.
- `tests/routes/brand_kits/`: the super admin gate on the master kit.
