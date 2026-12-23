# Local development and verification

Use this reference for local setup, backend checks, and live evaluations.
The root [README](../../README.md) documents the complete Make target list.

## Local services

Docker Compose expects local env files under `.local/`; they are intentionally
not committed. The Compose `init` service creates them for Docker-only use;
`make bootstrap` invokes the same initialiser and installs dependencies;
the initialiser enables anonymous artifact sharing for local development while
the application default remains disabled for other environments;
`make dev` starts Postgres, migrates, and runs the API, worker, and web dev
servers. In that workflow only Postgres runs in Docker; the API, worker, and
web processes run locally, and `make dev-kill` stops all three. PostgreSQL 18
uses the major-aware `/var/lib/postgresql` mount and a dedicated
`praxis-postgres-18-data` volume. `make compose-dev` runs the complete
development stack in Docker using `docker-compose.dev.yml`, while
`make quickstart` runs the default production-image stack and prompts for an
LLM provider key if none is configured; `make quickstart-detached` runs the
same stack in the background. The migrate, API, and worker containers run as
`PRAXIS_UID:PRAXIS_GID` (default `1001:1001`, the image user). Make exports the
host user's IDs so the containers can read the mode-600
`local.secrets.env` and write `.local/data` under Docker Engine on Linux.
The Vite development server also builds and serves the email editor and
preview frame pages (`/editor-frame.html`, `/preview-frame.html`) with the
same headers nginx sends in production (`apps/web/vite-frame-pages.ts`), so
email previews load remote images and run their script locally as they do in
production.
Make detects both `docker compose` and legacy `docker-compose`. When changing Docker
behaviour: keep local services bound to
`127.0.0.1`, keep production images small and non-root, and do not bake
runtime secrets into images.

## Media renderer

The media renderer cuts and encodes video in an isolated container. It's
optional. To use it, add these settings to `apps/api/.env`:

```bash
MEDIA_RENDERER_URL=http://127.0.0.1:8090
MEDIA_RENDERER_AUTH=none
```

`make dev` then builds and starts it with the `media` Compose profile, bound to
`127.0.0.1:8090` (override with `PRAXIS_MEDIA_RENDERER_PORT`). Without
`MEDIA_RENDERER_URL`, `make dev` skips it. The container runs as a non-root
user with a 4 GiB memory limit and keeps running after `make dev` stops, like
Postgres. It fetches inputs only from `http://host.docker.internal:8000/`, the
local API.

`MEDIA_RENDERER_AUTH=none` is accepted only when `ENVIRONMENT=local`; other
environments use `google_id_token` or `shared_secret`. Run the
renderer tests with `make media-renderer-check`, and the shared isolation
driver's tests with `make isolation-driver-check`; each builds a `test` image
target and runs it with `docker run --rm --init`.

## Data science service

The data science service runs forecasting models on CPU in an isolated
container for the `forecast_series` tool. Set
`DATA_SCIENCE_URL=http://127.0.0.1:8091` and `DATA_SCIENCE_AUTH=none` in
`apps/api/.env`; `make dev` then starts it with the `data-science` Compose
profile, bound to `127.0.0.1:8091` (override with
`PRAXIS_DATA_SCIENCE_PORT`). It runs as a non-root user with a 4 GiB memory
limit and fetches no URLs. Run its tests with `make datascience-check`. See
[Data science service](data-science-service.md).

## Compute service

The compute service runs the document and dataset worker code in an isolated
container. It's optional: without it, the API runs that work in its own worker
processes. To send the work to it, set `COMPUTE_URL=http://127.0.0.1:8092`
and `COMPUTE_AUTH=none` in `apps/api/.env`; `make dev` then starts it with the
`compute` Compose profile, bound to `127.0.0.1:8092` (override with
`PRAXIS_COMPUTE_PORT`). It runs as a non-root user with a 2 GiB memory limit,
and fetches only from the local API's storage routes, which it reaches at
`ISOLATED_SERVICE_LOCAL_STORAGE_URL` (`http://host.docker.internal:8000` by
default). Run its tests with
`make compute-check`. See
[Compute service](compute-service.md).

## Backend tests

The following contracts apply in this area:

- Keep API tests organised by intent under `apps/api/tests`: `contract`,
  `routes`, `services`, `integration`, `integrations`, `middleware`,
  `scenarios`, and `utils`, with shared helpers in `factories/` and `support/`.
  Runtime behaviour changes should add or update a deterministic
  `tests/scenarios/` case through the shared scenario helper. Do not add
  random root-level `test_*.py` files. Test key behaviour and high-risk flows
  rather than creating one test file per route or service operation by
  default.
- Pytest is configured in `apps/api/pyproject.toml` with
  `asyncio_mode = "auto"`, so async test functions run without per-module
  markers.
- Database-backed tests run against a real Postgres and skip cleanly unless
  `TEST_DATABASE_URL` is set; `make api-test` provisions the local test
  database and sets that variable automatically. Use the fixtures in
  `conftest.py` and the helpers in `tests/factories/` and `tests/support/`
  instead of hand-rolling setup. The session fixture serialises pytest
  processes that target the same mutable test database; do not bypass that
  fixture for database-backed tests. Live LLM calls are blocked in tests.
- `make api-test` runs pytest in parallel with pytest-xdist on 4 workers
  (`make api-test API_TEST_WORKERS=8` to change it); CI uses `-n auto`. Each
  worker gets its own database, named after the test
  database with the worker id appended (for example `praxis_test_gw0`), which
  the session fixture creates and migrates on first use.
- The shared database fixture runs ordinary test sessions under `praxis_app`.
  Multi-workspace fixtures must switch tenant context explicitly; use a
  maintenance session only when the behaviour under test is intentionally
  cross-workspace or system-owned.
- An autouse fixture mounts every runtime tool eagerly, so scripted models
  can call tools without searching for them first. Mark a test with
  `@pytest.mark.deferred_tools` to keep deferred loading and tool search.
- Live-model behaviour evaluations live outside pytest under `apps/api/evals`
  and run only through the explicit `make evals` target with `EVALS_MODEL`
  and matching provider credentials. The same command first runs live memory
  dedup calibration through the configured embedding provider, so its
  credential must also be available. These evals must never enter `make check`.

## Backend commands

From `apps/api/`, use these commands:

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run uvicorn main:app --reload --port 8000 --no-access-log
```

After `make bootstrap`, start the local database, apply migrations, and check
for schema drift from the repository root:

```bash
make db-up
make db-wait
make migrate
make api-migrations-check
```

The migration targets export `apps/api/.env` before invoking Alembic.
Alembic reads its database URL from the shell environment; it does not load
the application's `.env` file itself. For direct migration commands, see
[Create a migration](database.md#create-a-migration).

From the repository root, `make api-test` provisions Postgres and sets
`TEST_DATABASE_URL`. Direct `uv run pytest` from `apps/api/` requires that
variable for database-backed coverage; add `-n 4` to run it in parallel.

To run opt-in live evaluations from the repository root, supply model and
embedding credentials and select the model:

```bash
EVALS_MODEL=openai:gpt-6-luna make evals
```

`EVALS_JUDGE_MODEL`, in the same form, picks a different judge when the eval
model's provider refuses structured output. See `apps/api/evals/README.md`.
