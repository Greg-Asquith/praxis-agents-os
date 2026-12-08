<!-- docs/implementation/brand-kits.md -->

# Brand Kits

Read this before changing Brand Kits, the master kit, or their routes. Backend
paths are relative to `apps/api/`; web paths to `apps/web/`.

A Brand Kit holds one brand's colours, fonts, logos, voice, rules, and imagery
style. A workspace has any number of kits, one per brand it works for. The
deployment can also have one **master kit**: the brand of the company that runs
it. People manage kits in **Workspace Settings > Brand Kits**
(`/workspace-settings?tab=brand-kits`).

Agents don't use kits yet. Reading a brand guide into a draft, the conversation's
kit, creative tool defaults, and Office templates are pending in
[plan 368](../plans/workspace/368-brand-kit.md).

## Records

- `models/brand_kit.py`: `brand_kits` and `brand_kit_logos`, created in
  `core_0095`. Pydantic models in `services/brand_kits/schemas.py` own the JSONB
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
| `POST /brand-kits/`, `PATCH` and `DELETE /brand-kits/{id}` | Owners, admins, and members. |
| `POST /brand-kits/{id}/move` | An owner or admin of both workspaces. |
| `/brand-kits/platform` | Super admins. |

Every write records an audit event with resource type `brand_kit`.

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
- `tests/services/brand_kits/`: logo ownership and type, revision pinning, and
  moving.
- `tests/routes/brand_kits/`: the super admin gate on the master kit.
