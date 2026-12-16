# Praxis Agents OS

[![CI](https://github.com/Greg-Asquith/praxis-agents-os/actions/workflows/ci.yml/badge.svg)](https://github.com/Greg-Asquith/praxis-agents-os/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB.svg)](https://www.python.org/)
[![Node.js 24](https://img.shields.io/badge/Node.js-24-5FA04E.svg)](https://nodejs.org/)

Praxis Agents OS is the open source platform behind
[Praxis Agents](https://www.praxis-agents.ai/). It gives teams one place to
create agents, talk with them, approve sensitive actions in the tools they
use, schedule work, connect data, and audit what happened afterwards.

[![Watch the Praxis Agents OS launch video](https://img.youtube.com/vi/iEHWiGvVpT8/maxresdefault.jpg)](https://youtu.be/iEHWiGvVpT8)

The codebase is intentionally compact enough for a small team to understand,
run, and maintain. The complexity stays in the platform so users get clear
defaults, visible controls, and a useful audit trail.

Praxis is not an agent orchestration framework like LangGraph or a visual
workflow builder in the Dify/n8n class. It is a self-hosted operating
environment for teams that need workspace boundaries, role-based access,
audited tool dispatch, and approval-gated side effects around the agents they
run.

<!-- Screenshot: seeded Home action surface -->

## Quickstart (Docker only)

You need Docker, Make, and an API key for OpenAI, Anthropic, Google, or Meta. The
Docker quickstart does not require Python, Node.js, `uv`, or `pnpm` on your
machine. macOS includes Make with the Xcode Command Line Tools; on a fresh
Ubuntu or Debian server, install it with `sudo apt install make`.

```bash
git clone https://github.com/Greg-Asquith/praxis-agents-os.git
cd praxis-agents-os
make quickstart
```

`make quickstart` checks Docker, asks for an LLM API key (any
of the four providers; it recognises the key by its prefix), creates the
local configuration, runs database migrations, builds the production
images, and starts Praxis at `http://localhost:3000`. Sign up, then create a
workspace and your first agent. OpenRouter keys (`sk-or-...`) are not
supported at this time.

The stack runs in the foreground; stop it with `Ctrl+C`. On a server, run
`make quickstart-detached` to start it in the background, `make compose-logs`
to follow its logs, and `make compose-down` to stop it. The local database is
preserved as a Docker Volume either way.

To run without Make — for example from Windows PowerShell or Command Prompt —
put the key in the process environment and run Compose directly:

```bash
OPENAI_API_KEY=sk-your-key docker compose up --build
```

In PowerShell, set the variable first with
`$env:OPENAI_API_KEY = "sk-your-key"` (`ANTHROPIC_API_KEY`,
`GOOGLE_API_KEY`, and `META_AI_API_KEY` work the same way). Local values are written only beneath
`.local/` and `apps/api/.env`, both ignored by Git.

### Run Compose directly on Linux

The API, worker, and migration containers run as your host user so they can
read the private `.local/targets/local.secrets.env` file and write local
storage. Make passes your user and group IDs automatically. When you run
`docker compose` yourself on a Linux host, export them first:

```bash
export PRAXIS_UID="$(id -u)" PRAXIS_GID="$(id -g)"
docker compose up -d
```

Docker Desktop on macOS and Windows maps file ownership for you, so this step
is only needed with Docker Engine on Linux.

### Run a scripted install

When the quickstart runs without a terminal, for example from a provisioning
script, it can't prompt for a key. Create the local configuration, save the key
from your secret manager, then start the stack:

```bash
docker compose run --rm init
printf '%s\n' "$OPENAI_API_KEY" | sh apps/api/bin/replace_env_value.sh \
  .local/targets/local.secrets.env OPENAI_API_KEY
make quickstart-detached
```

Use `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`, or `META_AI_API_KEY` as the last argument for those
providers. The script reads the value from standard input, so the key stays out
of your shell history and process list.

## What's included

The core platform is wired end to end (API, worker, and UI):

- Auth and identity: password, OAuth, and TOTP sign-in, sessions, users, and
  workspaces with memberships and invitations.
- Agents and conversations: configurable agents, SSE chat with live tool
  calls, approval workflows with resumption, delegation between agents, and run
  cancellation, plus provenance-tracked memory with core-memory prompt
  injection and operator review, correction, archive, and purge.
- Tooling: a typed tool registry with a single audited dispatch choke point,
  a tool catalog surface, per-agent tool policies, workspace-defined classifiers
  managed from Workspace Settings, and a basic behavior evaluation harness
  (`make evals`, intentionally outside `make check`).
- Files, skills, and Knowledge Base: signed two-phase uploads, immutable
  revisions, background markdown extraction, agent file tools, skill
  management with document pipelines, and pgvector-backed document retrieval
  with hybrid keyword and semantic search, agent tools, and an operator UI.
- Integrations and context: Gmail, Google Ads, Google Analytics, and Google
  Search Console over OAuth; Airtable with API keys; and BigQuery, Google Ads,
  and Google Analytics with service-account connections.
  [Meta Ads](docs/implementation/integrations/meta-ads.md) connects with a
  System User access token and discovers ad accounts for active context and
  Context Groups. Agents can run bounded Insights reports with background
  fallback and retained-result previews, read account totals and advertising
  objects, discover custom conversions with names in Insights, read recent
  change history, read an object's full targeting and ad content, check what
  stops delivery, read Meta's opportunity score and recommendations routed to
  Praxis tools, list the Pages, Instagram accounts, media, recent posts,
  pixels, apps, and audiences an account can advertise with, find targeting
  options, and estimate audience sizes. With approval, agents can upload
  images and videos, create campaigns and ad sets (paused unless asked),
  create up to 50 image, video, carousel, and existing post ads in existing ad
  sets with every Meta automatic change off unless the operator turns it on,
  copy ads into other ad sets, turn objects on or off, change budgets,
  schedule budget increases for busy periods, and change ad set names,
  schedules, bids, spend limits, EU names, goals, conversion events,
  attribution, frequency caps, ad scheduling, who the ad sets reach, and where
  their ads show, and rename ads or set when sale and app ads start and stop.
  They can also build a new campaign with up to 10 ad sets and 50 ads in one
  approval, and turn it on once everything is built and confirmed.
  Search Console connections discover verified properties for active context;
  agents can query bounded, typed organic-search performance, list submitted
  sitemap status, resubmit sitemaps with approval and read-after-write evidence,
  and inspect the indexed status of requested URLs against the most specific
  selected property. When an operator enables the Indexing API, agents can send
  approval-only notifications for eligible job posting and livestream video
  pages from properties where the connected account is an Owner. Google still
  decides when and whether to crawl or index each page. Google Analytics agents
  can discover exact standard and custom report fields, check which fields can
  be added to a compatible standard report, and run bounded, typed standard and
  realtime GA4 reports. They can also verify which Google Ads accounts are
  linked to each selected Analytics property before comparing cross-channel
  results.
  Discovered resources can be combined in the context hub and selected for
  conversations and schedules.
- Artifacts: dedicated immutable revisions, approval-gated agent creation and
  updates, first-party conversation cards, workspace list/detail/version
  management, append-only edit and restore flows, and expiring, revocable
  anonymous share links served cookie-free behind a self-contained CSP.
- Code Mode: agents can run sandboxed multi-tool scripts whose nested tool
  calls go through the same approval, audit, and provenance rules, pausing
  durably for mid-workflow approvals and resuming across restarts.
- Office documents: agents read, edit, and create PowerPoint, Excel, and
  Word files, and read rows from CSV files and saved results, with any
  configured model. Files are parsed in a bounded worker process on Praxis
  servers; edits save a new revision under the same approval and audit rules.
- Operations: agent schedules with a leased background worker, a generic jobs
  worker, audit and security event viewers, rotatable application encryption
  with an old-key removal proof, and an LLM model catalog.

Notifications exist as a backend service without routes or UI yet.

### No telemetry

Praxis sends no analytics or phone-home data. Observability is opt-in and runs
in infrastructure you configure.

## Repository layout

```text
.
+-- apps/
|   +-- api/      # FastAPI backend, worker, SQLAlchemy models, migrations
|   +-- web/      # Vite + React frontend
+-- docs/
|   +-- architecture/ # Stable runtime, governance, context, and threat-model notes
|   +-- guides/   # Operator-facing guides
+-- deploy/
|   +-- gcp/      # GCP deployment and security runbooks
+-- makefiles/    # Focused local-development and verification targets
+-- docker-compose.yml
+-- AGENTS.md     # Contributor and coding-agent guidance (per-app files in apps/)
+-- CONTRIBUTING.md
+-- LICENSE       # Apache License 2.0
+-- REVIEW.md     # Code-review focus areas
+-- README.md
```

Stable design references cover the [agent runtime](docs/architecture/agent-runtime.md),
[turn streaming and run durability](docs/architecture/agent-turn-streaming.md),
[governance](docs/architecture/governance.md),
[agent context](docs/architecture/agent-context.md),
[integration packaging](docs/architecture/integration-packaging.md),
[integration events](docs/architecture/integration-events.md), and the
[threat model](docs/architecture/threat-model.md).

## Technology

Backend:

- Python 3.12
- FastAPI
- SQLAlchemy 2 with async Postgres access
- Alembic migrations
- Pydantic settings
- pydantic-ai for the agent runtime
- `uv` for dependency management

Frontend:

- React 19
- Vite
- TypeScript
- Tailwind CSS 4
- TanStack Router and TanStack Query
- shadcn/base-nova components
- `pnpm` for dependency management

Local infrastructure:

- Postgres 18 with pgvector available; pgvector is enabled by Alembic migration
- Docker Compose for local service orchestration

## Contributor prerequisites

Install these before running the apps locally:

- Python 3.12
- `uv`
- Node.js 24
- `pnpm`
- Docker Desktop or another Docker Compose compatible runtime

## Local Make targets

The root `Makefile` wraps the common local development flow and includes
sectioned targets from `makefiles/`.

Create missing local env files and install dependencies:

```bash
make bootstrap
```

`make bootstrap` runs `make doctor` first. The doctor checks the contributor
toolchain with install hints when a version is missing.

Start the local database, apply migrations, and run the API, worker, and web
app together:

```bash
make dev
```

Useful focused targets:

```bash
make db-up
make migrate
make api-dev
make worker-dev
make web-dev
make api-test
make check
make compose-dev
make doctor
make dev-kill
```

`make dev` runs the API at `http://localhost:8000` and the web app at
`http://localhost:3000`. It also runs `python -m workers.main` as a separate
local process under `watchfiles`; only Postgres runs in Docker in this mode.
The worker reloads when backend/provider code or `apps/api/.env` changes, and
`make dev-kill` stops all three local processes. `make compose-dev` is the
alternative where API, worker, and web all run in Docker.

`make check` runs the full quality gate for both apps: backend lint and format
checks, the migration-drift check, the database-backed API test suite
(provisioning the local test database automatically), and the complete
frontend check.

## Develop the backend

Start a Postgres database first. The default `apps/api/.env.example` expects
Postgres at `localhost:5432`; the bundled Compose database service starts a
local Postgres instance with pgvector available:

```bash
docker compose up -d postgres
```

From `apps/api`:

```bash
cp .env.example .env
uv sync
uv run alembic upgrade heads
uv run uvicorn main:app --reload --port 8000 --no-access-log
```

The API reads configuration from environment variables or `.env`. Local
defaults are documented in `apps/api/.env.example`.

Background work (agent schedules and the generic jobs queue) runs in a
separate worker process:

```bash
uv run python -m workers.main
```

Cloud SDKs are optional extras bundled once per cloud provider. Local
development defaults to local providers and installs no cloud SDKs. For an
AWS-backed deployment, for example, the single `aws` extra supplies both
storage and secrets dependencies:

```bash
uv sync --extra aws
docker build --build-arg CLOUD_EXTRA=aws apps/api
```

Supported cloud extras are `gcp`, `aws`, and `azure`.

Cloud storage also requires a deployment-unique `WORKSPACE_BUCKET_PREFIX`.
GCS deployments must set `GCP_PROJECT_ID` and the immutable
`GCS_WORKSPACE_BUCKET_LOCATION`; S3 deployments must set `AWS_ACCOUNT_ID` and
`AWS_REGION` so workspace buckets use the account-regional namespace. The S3
account/region suffix reduces the permitted prefix length, which settings
validation reports before startup.

### Provision cloud storage

Praxis creates one private bucket or container for each workspace.
Workspace creation queues this work; the first private write or signed upload
also provisions synchronously as a race-safe backstop. The shared public
bucket/container is different: create it before deployment, configure its
intended public object access separately, and set the provider-specific public
resource variable shown below. Praxis does not create or harden that shared
public resource.

The API and worker must use the same runtime identity and storage configuration.
Grant that identity only the capabilities used by the selected provider:

| Provider   | Required configuration                                                                                                                        | Runtime identity capabilities                                                                                                                                                                                                                                                                                                |
| ---------- | --------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| GCS        | `GCP_PROJECT_ID`, `GCS_PUBLIC_ASSETS_BUCKET`, `GCS_WORKSPACE_BUCKET_LOCATION`                                                                 | Get, create, and update buckets; create, read, copy, and delete objects. For signed URLs with Cloud Run or other metadata-server credentials, enable the IAM Service Account Credentials API and grant `iam.serviceAccounts.signBlob` on the runtime service account.                                                        |
| S3         | `S3_PUBLIC_ASSETS_BUCKET`, `AWS_ACCOUNT_ID`, `AWS_REGION`, `PUBLIC_ASSETS_BASE_URL`                                                           | Create and inspect buckets; set public-access block, encryption, ownership, versioning, policy, and tags; read, write, copy, and delete objects. Account-regional workspace buckets are unsupported in `me-south-1` and `me-central-1`.                                                                                      |
| Azure Blob | `AZURE_STORAGE_ACCOUNT_NAME`, `AZURE_STORAGE_PUBLIC_CONTAINER`; optionally `AZURE_STORAGE_ACCOUNT_URL` and `AZURE_MANAGED_IDENTITY_CLIENT_ID` | Create and inspect containers; update metadata and access policy; read, write, copy, and delete blobs. Signed URLs also require `Microsoft.Storage/storageAccounts/blobServices/generateUserDelegationKey/action`; `Storage Blob Data Contributor` plus `Storage Blob Delegator` are suitable built-in-role starting points. |

Platform-private storage uses a separate deployment-owned resource configured
with `GCS_PLATFORM_PRIVATE_BUCKET`, `S3_PLATFORM_PRIVATE_BUCKET`, or
`AZURE_STORAGE_PLATFORM_PRIVATE_CONTAINER`. These settings are required when
the platform storage class is used. The name must differ from the public
resource and must not use the reserved `WORKSPACE_BUCKET_PREFIX-` namespace.
S3 and Azure provision and harden this resource on the first platform write,
signed upload, or promotion. Grant the runtime identity the provisioning
capabilities above on the platform resource too. For S3, choose a globally
unique name; `AWS_REGION` sets its location. GCP bootstrap provisions the GCS
platform bucket with the deployment's explicit `ENV_FILE` and typed approval. See the
[storage contracts](docs/implementation/storage-and-files.md#platform-private-storage)
for isolation and verification limits.

Plan capacity before adopting bucket-per-workspace storage. S3 accounts default
to 10,000 general-purpose buckets (an adjustable quota). GCS limits bucket
creation and deletion to roughly one request every two seconds per project, so
workspace bursts may temporarily retry through the jobs worker. Monitor failed
`storage.provision_workspace_bucket` jobs and request quota changes or revisit
the storage topology before those limits bind; do not silently fall back to a
shared private bucket.

The database server must expose the `vector` extension. Alembic enables it
with `CREATE EXTENSION IF NOT EXISTS "vector"` during core migrations; if the
provider does not make pgvector available, migration fails instead of silently
degrading.

Important notes:

- The local API runs at `http://localhost:8000` with the command above.
- Anonymous OpenAPI, Swagger UI, and ReDoc routes are disabled. Authenticated
  users can fetch the schema from `GET /api/v1/meta/openapi.json`, and each
  successful CI run uploads it as an `openapi-spec` workflow artifact.
- The app verifies database connectivity at startup.

Backend checks:

```bash
cd apps/api
uv run ruff check .
uv run ruff format --check .
uv run alembic check
uv run pytest
```

The API test suite lives under `apps/api/tests`, organized by intent.
Database-backed tests skip cleanly unless `TEST_DATABASE_URL` is set — run
`make api-test` from the repo root to provision the local test database and
run the full suite. When you add behavior, add focused tests alongside it.

## Manage database migrations

Alembic has separate migration heads for core tables and app tables.

From `apps/api`, apply all migrations:

```bash
uv run alembic upgrade heads
```

Create a core-schema migration:

```bash
uv run alembic revision --autogenerate \
  --head core@head \
  --version-path alembic/versions/core \
  -m "describe core schema change"
```

Create an app-schema migration:

```bash
uv run alembic revision --autogenerate \
  --head app@head \
  --version-path alembic/versions/app \
  -m "describe app schema change"
```

## Develop the frontend

From `apps/web`:

```bash
pnpm install
pnpm dev
```

The development server runs at `http://localhost:3000`.

Frontend checks:

```bash
cd apps/web
pnpm check
```

`pnpm check` runs the full gate: typecheck, eslint (zero warnings), the
Vitest unit tests, prettier, knip dead-code detection, dependency-cruiser
architecture rules, and the production build.

## Use Docker Compose

The root `docker-compose.yml` defines local Postgres, API, worker, and web
services. Its one-shot `init` service creates missing local configuration, and
its one-shot migration service must finish before the API or worker starts.
Plain `docker compose up` uses the production images intended for deployment.
`make compose-dev` adds `docker-compose.dev.yml` for bind mounts and hot
reload.

Compose commands in Make automatically use `docker compose` when available
and fall back to `docker-compose`. You can override the detected command, for
example `make COMPOSE=podman-compose db-up`.
For a parallel smoke stack, override `PRAXIS_API_PORT`, `PRAXIS_WEB_PORT`,
and `PRAXIS_API_BASE_URL`; the default ports remain 8000 and 3000.

Intended local service URLs:

- Web: `http://localhost:3000`
- API: `http://localhost:8000`
- Postgres: `postgresql://postgres:postgres@localhost:5432/postgres`

Use `make bootstrap` and `make dev` for the default local development loop.
The manual backend and frontend commands above are useful when you need to
run one app in isolation.

## Operations

Back up Postgres with `pg_dump`, including when using the Compose database:
conversations, configuration, and the audit trail all live there. Keep file
storage and secret-provider backups aligned with the same recovery point.

For a non-Compose production upgrade, stop the worker first, apply
`alembic upgrade heads`, then start the API and worker against the migrated
schema. The local Compose paths perform that sequence automatically.

Outside local development, provision the `praxis_app` login and its
credential before applying migrations, then configure `DATABASE_URL` with
that login. Configure `DATABASE_MAINTENANCE_URL` with a distinct owning
migration role. Migration `core_0032` creates `praxis_app` without a password
when the role is absent, so password- or certificate-based deployments must
set the login credential through their database administration layer. API and
worker startup verify that the runtime connection authenticates directly as
`praxis_app` and that the maintenance connection uses a different role.

Production deployment targets cloud infrastructure. Outside
`ENVIRONMENT=local`, Praxis requires cloud-backed storage and a cloud secret
manager. A production email transport and public cloud deployment guides are
pending. The Docker quickstart is the supported installation path for this
release.

Self-service password reset is pending. An instance operator can
recover an account through the super-admin password-management route after
configuring `SUPER_ADMIN_EMAILS`; keep a tested administrative recovery path
for every production deployment.

## Project direction

The core platform is in place, including sandboxed code execution (Code Mode).
Development focuses on expanding what agents can do through user-developed apps that
live inside Praxis under the same identity, approval, and audit boundaries.

## Contributing

Start with [CONTRIBUTING.md](CONTRIBUTING.md), then read
[AGENTS.md](AGENTS.md) and the app-specific guidance for the area you are
changing. [REVIEW.md](REVIEW.md) explains what code review focuses on.

In short:

- Keep changes small and deliberate.
- Prefer clear domain logic over generic framework code.
- Do not commit secrets or local generated files.
- Update docs when setup, commands, schema, or architecture change.
- Run the relevant checks (`make check`) before opening a PR.

## License

Apache License 2.0. See `LICENSE`.
