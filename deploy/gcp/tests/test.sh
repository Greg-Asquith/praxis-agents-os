#!/usr/bin/env bash
# deploy/gcp/tests/test.sh

# Source assertions match literal shell variable references.
# shellcheck disable=SC2016

set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GCP_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
REPO_ROOT="$(cd "$GCP_DIR/../.." && pwd)"
TEST_TMP=$(mktemp -d "${TMPDIR:-/tmp}/praxis-gcp-test.XXXXXX")
trap 'rm -rf "$TEST_TMP"' EXIT

bash -n "$GCP_DIR/bootstrap.sh" "$GCP_DIR/deploy.sh" "$SCRIPT_DIR/test.sh"
if grep -Eq 'declare[[:space:]]+-A' "$GCP_DIR/bootstrap.sh"; then
  echo "bootstrap must remain compatible with macOS Bash 3.2" >&2
  exit 1
fi

if grep -R -E -i \
  'workload.identity|WIF_POOL|WIF_PROVIDER|GITHUB_ALLOWED|DEPLOY_SERVICE_ACCOUNT' \
  "$GCP_DIR/bootstrap.sh" "$GCP_DIR/.env.example" "$GCP_DIR/README.md"; then
  echo "GCP deployment must remain operator-driven without GitHub Actions WIF" >&2
  exit 1
fi

# Cloud Run replacement resolves project resources through Cloud Resource
# Manager, so bootstrap must enable it before the first deployment.
grep -Fq -- 'cloudresourcemanager.googleapis.com' "$GCP_DIR/bootstrap.sh"

# Workspace bucket hardening changes IAM-governed settings such as Public
# Access Prevention. The runtime storage role therefore needs both sides of
# bucket IAM policy access in addition to bucket metadata updates.
grep -Fq -- 'storage.buckets.getIamPolicy' "$GCP_DIR/bootstrap.sh"
grep -Fq -- 'storage.buckets.setIamPolicy' "$GCP_DIR/bootstrap.sh"
grep -Fq -- '--role=roles/iam.serviceAccountTokenCreator' "$GCP_DIR/bootstrap.sh"
grep -Fq -- 'helpers.py" storage-cors "$ALLOWED_CORS_ORIGINS"' "$GCP_DIR/bootstrap.sh"
grep -Fq -- '--cors-file="$public_assets_cors_file"' "$GCP_DIR/bootstrap.sh"
if grep -Fq -- '"origin": ["*"]' "$GCP_DIR/bootstrap.sh"; then
  echo "public-assets bucket CORS must not allow wildcard origins" >&2
  exit 1
fi

# PostgreSQL built-in users require a password at creation time. Keep generated
# credentials redacted from previews and ensure the matching database URLs are
# written directly to Secret Manager rather than left as a manual runbook step.
grep -Fq -- '--type=BUILT_IN --password="$maintenance_password"' "$GCP_DIR/bootstrap.sh"
grep -Fq -- '--type=BUILT_IN --password="$runtime_password"' "$GCP_DIR/bootstrap.sh"
grep -Fq -- "'postgresql+asyncpg://%s:%s@/%s?host=/cloudsql/%s:%s:%s'" \
  "$GCP_DIR/bootstrap.sh"
grep -Fq -- 'add_secret_version "$database_url_secret_id" "$runtime_database_url"' \
  "$GCP_DIR/bootstrap.sh"
grep -Fq -- 'add_secret_version "$maintenance_url_secret_id" "$maintenance_database_url"' \
  "$GCP_DIR/bootstrap.sh"
if grep -Fq -- '--password="$ADMIN_PW"' "$GCP_DIR/README.md"; then
  echo "database credential generation must not remain a manual runbook step" >&2
  exit 1
fi
if grep -Fq -- 'from cryptography.fernet import Fernet' "$GCP_DIR/README.md"; then
  echo "GCP bootstrap follow-up commands must not require the API virtualenv" >&2
  exit 1
fi
grep -Fq -- 'base64.urlsafe_b64encode(secrets.token_bytes(32))' "$GCP_DIR/README.md"

cd "$REPO_ROOT/apps/api"
if [[ -x .venv/bin/python ]]; then
  PYTHON_BIN="$REPO_ROOT/apps/api/.venv/bin/python"
  "$PYTHON_BIN" "$SCRIPT_DIR/test_helpers.py"
else
  UV_CACHE_DIR="$TEST_TMP/uv-cache" uv run python "$SCRIPT_DIR/test_helpers.py"
  PYTHON_BIN="uv run python"
fi
cd "$REPO_ROOT"

"$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/rendered" "$GCP_DIR/.env.example" abcdef0123456789
test -s "$TEST_TMP/rendered/services/praxis-api.yaml"
test -s "$TEST_TMP/rendered/services/praxis-web.yaml"
test -s "$TEST_TMP/rendered/services/praxis-media-renderer.yaml"
test -s "$TEST_TMP/rendered/services/praxis-data-science.yaml"
test -s "$TEST_TMP/rendered/services/praxis-compute.yaml"
test -s "$TEST_TMP/rendered/jobs/praxis-migrate.yaml"
test -s "$TEST_TMP/rendered/jobs/praxis-worker.yaml"
if grep -R -E '\$\{[A-Za-z_][A-Za-z0-9_]*\}' "$TEST_TMP/rendered"; then
  echo "rendered manifest contains an unexpanded variable" >&2
  exit 1
fi
if [[ "$PYTHON_BIN" == "uv run python" ]]; then
  (cd "$REPO_ROOT/apps/api" && UV_CACHE_DIR="$TEST_TMP/uv-cache" uv run python \
    "$SCRIPT_DIR/validate_manifests.py" "$TEST_TMP/rendered")
else
  "$PYTHON_BIN" "$SCRIPT_DIR/validate_manifests.py" "$TEST_TMP/rendered"
fi
grep -q 'autoscaling.knative.dev/maxScale: "1"' "$TEST_TMP/rendered/services/praxis-api.yaml"
grep -q 'run.googleapis.com/cpu-throttling: "false"' "$TEST_TMP/rendered/services/praxis-api.yaml"
grep -q 'run.googleapis.com/startup-cpu-boost: "true"' "$TEST_TMP/rendered/services/praxis-api.yaml"
grep -q 'path: /healthz' "$TEST_TMP/rendered/services/praxis-api.yaml"
if grep -q '/readyz' "$TEST_TMP/rendered/services/praxis-api.yaml"; then
  echo "API lifecycle probes must not use /readyz" >&2
  exit 1
fi
grep -A1 'name: RENDERER_MAX_INPUT_BYTES' "$TEST_TMP/rendered/services/praxis-media-renderer.yaml" \
  | grep -q 'value: "4294967296"'
grep -q 'timeoutSeconds: 960' "$TEST_TMP/rendered/services/praxis-media-renderer.yaml"

# The compute service may fetch only this deployment's workspace and platform-private buckets.
grep -A1 'name: RENDERER_ALLOWED_URL_PREFIXES' "$TEST_TMP/rendered/services/praxis-compute.yaml" \
  | grep -Fq 'value: "https://storage.googleapis.com/praxis-example-staging-,https://storage.googleapis.com/praxis-platform-example-staging/"'

# Its input limit and timeout must follow the API settings that decide what it's sent.
printf '\nAGENT_DATASET_MAX_CONVERSATION_BYTES=536870912\nAGENT_DATASET_TIMEOUT_SECONDS=120\n' \
  | cat "$GCP_DIR/.env.example" - > "$TEST_TMP/large-datasets.env"
"$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/large-datasets-render" \
  "$TEST_TMP/large-datasets.env" abcdef0123456789
compute_manifest="$TEST_TMP/large-datasets-render/services/praxis-compute.yaml"
grep -A1 'name: RENDERER_MAX_INPUT_BYTES' "$compute_manifest" | grep -q 'value: "536870912"'
grep -A1 'name: RENDERER_MAX_TIMEOUT_SECONDS' "$compute_manifest" | grep -q 'value: "120"'
grep -q 'timeoutSeconds: 180' "$compute_manifest"

# Compute memory must hold its files and child together.
sed 's/^COMPUTE_MEMORY=.*$/COMPUTE_MEMORY=1Gi/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/small-compute.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/small-compute-render" \
  "$TEST_TMP/small-compute.env" abcdef0123456789 \
  >"$TEST_TMP/small-compute.out" 2>&1; then
  echo "render unexpectedly accepted compute memory below its files and child" >&2
  exit 1
fi
grep -q 'COMPUTE_MEMORY must cover' "$TEST_TMP/small-compute.out"

# One nondefault source-video limit must reach uploads, workers, and the renderer.
sed 's/^MAX_FILE_SIZE_SOURCE_VIDEO=.*$/MAX_FILE_SIZE_SOURCE_VIDEO=2147483648/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/source-limit.env"
"$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/source-limit-render" \
  "$TEST_TMP/source-limit.env" abcdef0123456789
grep -A1 'name: RENDERER_MAX_INPUT_BYTES' \
  "$TEST_TMP/source-limit-render/services/praxis-media-renderer.yaml" | grep -q 'value: "2147483648"'
for manifest in services/praxis-api.yaml jobs/praxis-worker.yaml; do
  grep -A1 'name: MAX_FILE_SIZE_SOURCE_VIDEO' "$TEST_TMP/source-limit-render/$manifest" \
    | grep -q 'value: "2147483648"'
done

# Signed output URLs must outlive the longest render request.
sed 's/^MEDIA_RENDERER_TIMEOUT_SECONDS=900$/MEDIA_RENDERER_TIMEOUT_SECONDS=3000/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/short-staging-ttl.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/short-staging-ttl-render" \
  "$TEST_TMP/short-staging-ttl.env" abcdef0123456789 \
  >"$TEST_TMP/short-staging-ttl.out" 2>&1; then
  echo "render unexpectedly accepted staging URLs that expire mid-render" >&2
  exit 1
fi
grep -q 'MEDIA_STAGING_URL_TTL_SECONDS must be at least' "$TEST_TMP/short-staging-ttl.out"

# Renderer memory must hold its inputs, output, and child together.
sed 's/^MEDIA_RENDERER_MEMORY=.*$/MEDIA_RENDERER_MEMORY=8Gi/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/small-renderer.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/small-renderer-render" \
  "$TEST_TMP/small-renderer.env" abcdef0123456789 \
  >"$TEST_TMP/small-renderer.out" 2>&1; then
  echo "render unexpectedly accepted renderer memory below its inputs, output, and child" >&2
  exit 1
fi
grep -q 'MEDIA_RENDERER_MEMORY must cover' "$TEST_TMP/small-renderer.out"

# Every script interpreter the API or worker keeps must fit in its memory.
sed 's/^API_MEMORY=.*$/API_MEMORY=767Mi/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/small-api.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/small-api-render" \
  "$TEST_TMP/small-api.env" abcdef0123456789 \
  >"$TEST_TMP/small-api.out" 2>&1; then
  echo "render unexpectedly accepted an API smaller than its script interpreters" >&2
  exit 1
fi
grep -q 'API_MEMORY must cover AGENT_CODE_MODE_POOL_SIZE times' "$TEST_TMP/small-api.out"

# A brand guide sent inline to the Gemini Developer API needs its own room in the API.
sed -e 's/^BRAND_KIT_EXTRACTION_PROVIDER=.*$/BRAND_KIT_EXTRACTION_PROVIDER=google/' \
  -e 's/^API_MEMORY=.*$/API_MEMORY=768Mi/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/inline-guide.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/inline-guide-render" \
  "$TEST_TMP/inline-guide.env" abcdef0123456789 \
  >"$TEST_TMP/inline-guide.out" 2>&1; then
  echo "render unexpectedly accepted inline brand guides without API memory for them" >&2
  exit 1
fi
grep -q 'API_MEMORY must cover the script interpreters plus 256Mi for each brand guide' \
  "$TEST_TMP/inline-guide.out"

# PageSpeed needs its key bound as a secret, and the bootstrap's key stays restricted and unprinted.
sed 's/^PAGESPEED_ENABLED=.*$/PAGESPEED_ENABLED=true/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/pagespeed-unbound.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/pagespeed-unbound-render" \
  "$TEST_TMP/pagespeed-unbound.env" abcdef0123456789 \
  >"$TEST_TMP/pagespeed-unbound.out" 2>&1; then
  echo "render unexpectedly accepted PageSpeed without a PAGESPEED_API_KEY binding" >&2
  exit 1
fi
grep -q 'requires a PAGESPEED_API_KEY entry' "$TEST_TMP/pagespeed-unbound.out"
sed 's/^\(RUNTIME_SECRET_BINDINGS=.*\)$/\1,PAGESPEED_API_KEY=praxis-pagespeed-api-key/' \
  "$TEST_TMP/pagespeed-unbound.env" > "$TEST_TMP/pagespeed.env"
"$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/pagespeed-render" \
  "$TEST_TMP/pagespeed.env" abcdef0123456789
for manifest in services/praxis-api.yaml jobs/praxis-worker.yaml; do
  grep -A3 'name: PAGESPEED_API_KEY' "$TEST_TMP/pagespeed-render/$manifest" \
    | grep -q 'name: praxis-pagespeed-api-key'
done
grep -Fq -- '--api-target=service=pagespeedonline.googleapis.com' "$GCP_DIR/bootstrap.sh"
grep -Fq -- "--async --no-user-output-enabled --quiet" "$GCP_DIR/bootstrap.sh"
grep -Fq -- '[[ -z "$pagespeed_key" ]] || check_pagespeed_key_restriction "$pagespeed_key"' \
  "$GCP_DIR/bootstrap.sh"
pagespeed_check=$(sed -n '/^check_pagespeed_key_restriction() {/,/^}/p' "$GCP_DIR/bootstrap.sh")
run_pagespeed_check() {
  # shellcheck disable=SC2016 # The fakes expand inside the child shell.
  KEY_JSON="$1" SCRIPT_DIR="$GCP_DIR" GCP_PROJECT_ID=test-project bash -c \
    'die() { echo "$*" >&2; exit 1; }; gcloud() { printf "%s" "$KEY_JSON"; }; '"$pagespeed_check"'
    check_pagespeed_key_restriction projects/test-project/locations/global/keys/existing'
}
run_pagespeed_check \
  '{"restrictions":{"apiTargets":[{"service":"pagespeedonline.googleapis.com"}]}}'
for key_json in '{"displayName":"praxis-pagespeed"}' \
  '{"restrictions":{"apiTargets":[{"service":"pagespeedonline.googleapis.com"},{"service":"translate.googleapis.com"}]}}'; do
  if run_pagespeed_check "$key_json" 2>"$TEST_TMP/pagespeed-key.err"; then
    echo "bootstrap accepted a praxis-pagespeed key that isn't limited to PageSpeed Insights" >&2
    exit 1
  fi
  grep -q "isn't limited to PageSpeed Insights" "$TEST_TMP/pagespeed-key.err"
done

# App-domain share links render an empty origin as a string, never YAML null.
sed -e 's/^ARTIFACT_ORIGIN=.*$/ARTIFACT_ORIGIN=/' \
  -e 's/^ARTIFACT_ALLOW_APP_DOMAIN=.*$/ARTIFACT_ALLOW_APP_DOMAIN=true/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/app-domain.env"
"$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/app-domain-render" \
  "$TEST_TMP/app-domain.env" abcdef0123456789
for manifest in services/praxis-api.yaml jobs/praxis-worker.yaml jobs/praxis-migrate.yaml; do
  grep -A1 'name: ARTIFACT_ORIGIN$' "$TEST_TMP/app-domain-render/$manifest" | grep -q 'value: ""'
  grep -A1 'name: ARTIFACT_ALLOW_APP_DOMAIN$' "$TEST_TMP/app-domain-render/$manifest" \
    | grep -q 'value: "true"'
done
sed 's/^ARTIFACT_ORIGIN=.*$/ARTIFACT_ORIGIN=/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/empty-origin.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/empty-origin-render" \
  "$TEST_TMP/empty-origin.env" abcdef0123456789 \
  >"$TEST_TMP/empty-origin.out" 2>&1; then
  echo "render unexpectedly accepted an empty ARTIFACT_ORIGIN without ARTIFACT_ALLOW_APP_DOMAIN" >&2
  exit 1
fi
grep -q 'ARTIFACT_ORIGIN may be empty only when' "$TEST_TMP/empty-origin.out"

for manifest in \
  "$TEST_TMP/rendered/services/praxis-api.yaml" \
  "$TEST_TMP/rendered/jobs/praxis-worker.yaml"; do
  grep -A1 'name: MEDIA_RENDERER_URL' "$manifest" \
    | grep -q 'value: https://praxis-media-renderer-123456789012.europe-west4.run.app'
  grep -A1 'name: DATA_SCIENCE_URL' "$manifest" \
    | grep -q 'value: https://praxis-data-science-123456789012.europe-west4.run.app'
  grep -A1 'name: COMPUTE_URL' "$manifest" \
    | grep -q 'value: https://praxis-compute-123456789012.europe-west4.run.app'
done
grep -q 'value: drain' "$TEST_TMP/rendered/jobs/praxis-worker.yaml"
grep -A1 'name: GOOGLE_VERTEX_AI' "$TEST_TMP/rendered/jobs/praxis-migrate.yaml" \
  | grep -q 'value: "false"'
grep -A1 'name: GOOGLE_VERTEX_LOCATION' "$TEST_TMP/rendered/jobs/praxis-migrate.yaml" \
  | grep -q 'value: auto'
for manifest in \
  "$TEST_TMP/rendered/services/praxis-api.yaml" \
  "$TEST_TMP/rendered/jobs/praxis-worker.yaml"; do
  grep -A1 'name: GCS_PLATFORM_PRIVATE_BUCKET' "$manifest" \
    | grep -q 'value: praxis-platform-example-staging'
  grep -A1 'name: GOOGLE_VERTEX_AI' "$manifest" | grep -q 'value: "false"'
  grep -A1 'name: MICROSOFT_GRAPH_TENANT' "$manifest" | grep -q 'value: ""'
  grep -A1 'name: MICROSOFT_GRAPH_REQUESTS_PER_SECOND' "$manifest" | grep -q 'value: "4.0"'
  grep -A1 'name: OUTLOOK_MAIL_OAUTH_CLIENT_ID' "$manifest" | grep -q 'value: ""'
  grep -A1 'name: OUTLOOK_MAIL_OAUTH_TENANT' "$manifest" | grep -q 'value: ""'
  grep -A1 'name: OUTLOOK_MAIL_OAUTH_CREDENTIAL' "$manifest" | grep -q 'value: "client_secret"'
  grep -A1 'name: OUTLOOK_CALENDAR_OAUTH_CLIENT_ID' "$manifest" | grep -q 'value: ""'
  grep -A1 'name: OUTLOOK_CALENDAR_OAUTH_TENANT' "$manifest" | grep -q 'value: ""'
  grep -A1 'name: OUTLOOK_CALENDAR_MAX_RANGE_DAYS' "$manifest" | grep -q 'value: "62"'
  grep -A1 'name: SHAREPOINT_OAUTH_CLIENT_ID' "$manifest" | grep -q 'value: ""'
  grep -A1 'name: SHAREPOINT_OAUTH_TENANT' "$manifest" | grep -q 'value: ""'
  grep -A1 'name: SHAREPOINT_DISCOVERY_MAX_SITES' "$manifest" | grep -q 'value: "50"'
  grep -A1 'name: MICROSOFT_TEAMS_OAUTH_CLIENT_ID' "$manifest" | grep -q 'value: ""'
  grep -A1 'name: MICROSOFT_TEAMS_OAUTH_CREDENTIAL' "$manifest" | grep -q 'value: "client_secret"'
  grep -A1 'name: MICROSOFT_TEAMS_MAX_RANGE_DAYS' "$manifest" | grep -q 'value: "31"'
  grep -A1 'name: GOOGLE_VERTEX_LOCATION' "$manifest" | grep -q 'value: auto'
done

cp "$GCP_DIR/.env.example" "$TEST_TMP/microsoft-overrides.env"
cat >> "$TEST_TMP/microsoft-overrides.env" <<'ENV'
MICROSOFT_GRAPH_REQUESTS_PER_SECOND=8.0
OUTLOOK_MAIL_OAUTH_TENANT=mail.example.com
OUTLOOK_CALENDAR_OAUTH_TENANT=calendar.example.com
OUTLOOK_CALENDAR_MAX_RANGE_DAYS=31
SHAREPOINT_OAUTH_TENANT=sharepoint.example.com
SHAREPOINT_DISCOVERY_MAX_SITES=75
SHAREPOINT_OAUTH_CREDENTIAL=gcp_federated
ENV
"$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/microsoft-overrides-render" \
  "$TEST_TMP/microsoft-overrides.env" abcdef0123456789
for manifest in \
  "$TEST_TMP/microsoft-overrides-render/services/praxis-api.yaml" \
  "$TEST_TMP/microsoft-overrides-render/jobs/praxis-worker.yaml"; do
  grep -A1 'name: MICROSOFT_GRAPH_REQUESTS_PER_SECOND' "$manifest" | grep -q 'value: "8.0"'
  grep -A1 'name: OUTLOOK_MAIL_OAUTH_TENANT' "$manifest" | grep -q 'value: "mail.example.com"'
  grep -A1 'name: OUTLOOK_CALENDAR_OAUTH_TENANT' "$manifest" \
    | grep -q 'value: "calendar.example.com"'
  grep -A1 'name: OUTLOOK_CALENDAR_MAX_RANGE_DAYS' "$manifest" | grep -q 'value: "31"'
  grep -A1 'name: SHAREPOINT_OAUTH_TENANT' "$manifest" | grep -q 'value: "sharepoint.example.com"'
  grep -A1 'name: SHAREPOINT_DISCOVERY_MAX_SITES' "$manifest" | grep -q 'value: "75"'
  grep -A1 'name: SHAREPOINT_OAUTH_CREDENTIAL' "$manifest" | grep -q 'value: "gcp_federated"'
done

# A federated credential and a client-secret binding for one application stop the API at startup.
sed 's/^\(RUNTIME_SECRET_BINDINGS=.*\)$/\1,SHAREPOINT_OAUTH_CLIENT_SECRET=praxis-sharepoint-oauth-client-secret/' \
  "$TEST_TMP/microsoft-overrides.env" > "$TEST_TMP/federated-with-secret.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/federated-with-secret-render" \
  "$TEST_TMP/federated-with-secret.env" abcdef0123456789 \
  >"$TEST_TMP/federated-with-secret.out" 2>&1; then
  echo "render unexpectedly accepted a federated credential beside a client-secret binding" >&2
  exit 1
fi
grep -q 'requires removing SHAREPOINT_OAUTH_CLIENT_SECRET' "$TEST_TMP/federated-with-secret.out"

grep -Fq 'OUTLOOK_MAIL_OAUTH_CLIENT_SECRET' "$GCP_DIR/README.md"
grep -Fq 'OUTLOOK_CALENDAR_OAUTH_CLIENT_SECRET' "$GCP_DIR/README.md"
grep -Fq 'SHAREPOINT_OAUTH_CLIENT_SECRET' "$GCP_DIR/README.md"
grep -Fq 'MICROSOFT_TEAMS_OAUTH_CLIENT_SECRET' "$GCP_DIR/README.md"
grep -Fq -- 'apis+=(aiplatform.googleapis.com)' "$GCP_DIR/bootstrap.sh"
grep -Fq -- '--role=roles/aiplatform.user' "$GCP_DIR/bootstrap.sh"
test "$(grep -Fc -- '--role=roles/aiplatform.user' "$GCP_DIR/bootstrap.sh")" -eq 1
grep -B3 -F -- '--role=roles/aiplatform.user' "$GCP_DIR/bootstrap.sh" \
  | grep -Fq 'for service_account in "$API_SERVICE_ACCOUNT" "$WORKER_SERVICE_ACCOUNT"'
grep -A1 'name: WORKER_MAX_CONCURRENT_RUNS' "$TEST_TMP/rendered/jobs/praxis-worker.yaml" \
  | grep -q 'value: "2"'
grep -A1 'name: DB_MAINTENANCE_POOL_SIZE' "$TEST_TMP/rendered/jobs/praxis-worker.yaml" \
  | grep -q 'value: "1"'
grep -A1 'name: DB_MAINTENANCE_POOL_MAX_OVERFLOW' "$TEST_TMP/rendered/jobs/praxis-worker.yaml" \
  | grep -q 'value: "2"'
# The API and worker both validate worker and API job concurrency against the
# pool sizes, so each must receive every value.
for env_name in DB_POOL_SIZE DB_POOL_MAX_OVERFLOW DB_MAINTENANCE_POOL_SIZE \
  DB_MAINTENANCE_POOL_MAX_OVERFLOW AI_USAGE_DB_POOL_SIZE AGENT_RUN_MAX_CONCURRENT_TURNS \
  WORKER_MAX_CONCURRENT_RUNS JOBS_API_CONCURRENCY; do
  grep -q "name: ${env_name}$" "$TEST_TMP/rendered/services/praxis-api.yaml"
  grep -q "name: ${env_name}$" "$TEST_TMP/rendered/jobs/praxis-worker.yaml"
done
grep -A1 'name: AGENT_RUN_MAX_CONCURRENT_TURNS' "$TEST_TMP/rendered/services/praxis-api.yaml" \
  | grep -q 'value: "2"'
for manifest in \
  "$TEST_TMP/rendered/services/praxis-api.yaml" \
  "$TEST_TMP/rendered/jobs/praxis-worker.yaml"; do
  grep -A1 'name: KB_ANNOTATION_PROVIDER' "$manifest" | grep -q 'value: "openai"'
  grep -A1 'name: KB_ANNOTATION_MODEL' "$manifest" | grep -q 'value: "gpt-6-luna"'
  grep -A1 'name: BRAND_KIT_EXTRACTION_PROVIDER' "$manifest" | grep -q 'value: "openai"'
  grep -A1 'name: BRAND_KIT_EXTRACTION_MODEL' "$manifest" | grep -q 'value: "gpt-6-luna"'
  grep -A1 'name: KB_FOLDER_IMPORT_MAX_FILES' "$manifest" | grep -q 'value: "200"'
  grep -A1 'name: AGENT_DATASET_MAX_CONVERSATION_BYTES' "$manifest" | grep -q 'value: "262144000"'
  grep -A1 'name: DEFAULT_IMAGE_GENERATION_MODEL' "$manifest" | grep -q 'value: "nano-banana-3"'
  grep -A1 'name: DEFAULT_VIDEO_GENERATION_MODEL' "$manifest" | grep -q 'value: "omni-1.2-flash"'
done
grep -q 'maxRetries: 0' "$TEST_TMP/rendered/jobs/praxis-worker.yaml"
if grep -R -q --exclude='test.sh' 'PUBLIC_ASSET_PREFIX\|/assets$' "$GCP_DIR"; then
  echo "deployment helpers must preserve the application's existing public object keys" >&2
  exit 1
fi

for invalid_private_bucket in empty public workspace; do
  if [[ "$invalid_private_bucket" == empty ]]; then
    sed 's/^GCS_PLATFORM_PRIVATE_BUCKET=.*/GCS_PLATFORM_PRIVATE_BUCKET=/' \
      "$GCP_DIR/.env.example" > "$TEST_TMP/private.env"
    expected='required variable GCS_PLATFORM_PRIVATE_BUCKET is unset or empty'
  elif [[ "$invalid_private_bucket" == workspace ]]; then
    sed 's/^GCS_PLATFORM_PRIVATE_BUCKET=.*/GCS_PLATFORM_PRIVATE_BUCKET=praxis-example-staging-00000000000000000000000000000001/' \
      "$GCP_DIR/.env.example" > "$TEST_TMP/private.env"
    expected='GCS_PLATFORM_PRIVATE_BUCKET must not use the workspace bucket prefix'
  else
    sed 's/^GCS_PLATFORM_PRIVATE_BUCKET=.*/GCS_PLATFORM_PRIVATE_BUCKET=praxis-example-staging-public-assets/' \
      "$GCP_DIR/.env.example" > "$TEST_TMP/private.env"
    expected='GCS_PLATFORM_PRIVATE_BUCKET must differ from GCS_PUBLIC_ASSETS_BUCKET'
  fi
  for script in deploy bootstrap; do
    if (
      export GCS_PLATFORM_PRIVATE_BUCKET=ambient-private-bucket
      if [[ "$script" == deploy ]]; then
        "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/private-render" "$TEST_TMP/private.env"
      else
        "$GCP_DIR/bootstrap.sh" "$TEST_TMP/private.env"
      fi
    ) > "$TEST_TMP/private.out" 2>&1; then
      echo "$script unexpectedly accepted $invalid_private_bucket private bucket" >&2
      exit 1
    fi
    grep -Fq "$expected" "$TEST_TMP/private.out"
  done
done

sed '/^GCP_PROJECT_ID=/d' "$GCP_DIR/.env.example" > "$TEST_TMP/missing.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/missing-render" "$TEST_TMP/missing.env" abcdef0123456789 \
  >"$TEST_TMP/missing.out" 2>&1; then
  echo "render unexpectedly succeeded with GCP_PROJECT_ID missing" >&2
  exit 1
fi
grep -q 'required variable GCP_PROJECT_ID is unset or empty' "$TEST_TMP/missing.out"

# A misspelt service must stop the deploy rather than silently skip it.
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/typo-render" --services api,renderer \
  "$GCP_DIR/.env.example" abcdef0123456789 >"$TEST_TMP/typo.out" 2>&1; then
  echo "render unexpectedly succeeded with an unknown service" >&2
  exit 1
fi
grep -q "unknown service 'renderer'" "$TEST_TMP/typo.out"

sed 's/^WEB_MEMORY=512Mi$/WEB_MEMORY=256Mi/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/undersized-web.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/undersized-web-render" \
  "$TEST_TMP/undersized-web.env" abcdef0123456789 \
  >"$TEST_TMP/undersized-web.out" 2>&1; then
  echo "render unexpectedly accepted unsupported Cloud Run gen2 memory" >&2
  exit 1
fi
grep -q 'WEB_MEMORY must be at least 512Mi' "$TEST_TMP/undersized-web.out"

sed 's/^WORKER_MAX_CONCURRENT_RUNS=2$/WORKER_MAX_CONCURRENT_RUNS=0/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/invalid-worker-concurrency.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/invalid-worker-concurrency-render" \
  "$TEST_TMP/invalid-worker-concurrency.env" abcdef0123456789 \
  >"$TEST_TMP/invalid-worker-concurrency.out" 2>&1; then
  echo "render unexpectedly accepted zero worker concurrency" >&2
  exit 1
fi
grep -q 'WORKER_MAX_CONCURRENT_RUNS must be a positive integer' \
  "$TEST_TMP/invalid-worker-concurrency.out"

sed 's/^GOOGLE_VERTEX_AI=false$/GOOGLE_VERTEX_AI=enabled/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/invalid-vertex-flag.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/invalid-vertex-flag-render" \
  "$TEST_TMP/invalid-vertex-flag.env" abcdef0123456789 \
  >"$TEST_TMP/invalid-vertex-flag.out" 2>&1; then
  echo "render unexpectedly accepted an invalid Vertex AI flag" >&2
  exit 1
fi
grep -q 'GOOGLE_VERTEX_AI must be true or false' "$TEST_TMP/invalid-vertex-flag.out"

sed -e 's/^GOOGLE_VERTEX_AI=false$/GOOGLE_VERTEX_AI=true/' \
  -e 's/^GOOGLE_VERTEX_LOCATION=auto$/GOOGLE_VERTEX_LOCATION=eu/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/vertex.env"
"$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/vertex-render" \
  "$TEST_TMP/vertex.env" abcdef0123456789
for manifest in \
  "$TEST_TMP/vertex-render/services/praxis-api.yaml" \
  "$TEST_TMP/vertex-render/jobs/praxis-worker.yaml"; do
  grep -A1 'name: GOOGLE_VERTEX_AI' "$manifest" | grep -q 'value: "true"'
  grep -A1 'name: GOOGLE_VERTEX_LOCATION' "$manifest" | grep -q 'value: eu'
done

sed -e '/^GOOGLE_VERTEX_AI=/d' -e '/^GOOGLE_VERTEX_LOCATION=/d' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/legacy.env"
GOOGLE_VERTEX_AI=true GOOGLE_VERTEX_LOCATION=us-central1 \
  "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/legacy-render" \
  "$TEST_TMP/legacy.env" abcdef0123456789
for manifest in \
  "$TEST_TMP/legacy-render/services/praxis-api.yaml" \
  "$TEST_TMP/legacy-render/jobs/praxis-worker.yaml"; do
  grep -A1 'name: GOOGLE_VERTEX_AI' "$manifest" | grep -q 'value: "true"'
  grep -A1 'name: GOOGLE_VERTEX_LOCATION' "$manifest" | grep -q 'value: us-central1'
done

sed 's/^WORKER_MAX_CONCURRENT_RUNS=2$/WORKER_MAX_CONCURRENT_RUNS=3/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/oversized-worker-concurrency.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/oversized-worker-concurrency-render" \
  "$TEST_TMP/oversized-worker-concurrency.env" abcdef0123456789 \
  >"$TEST_TMP/oversized-worker-concurrency.out" 2>&1; then
  echo "render unexpectedly accepted worker concurrency without pool headroom" >&2
  exit 1
fi
grep -q 'WORKER_MAX_CONCURRENT_RUNS must not exceed the smaller runtime or maintenance database pool capacity minus one (2)' \
  "$TEST_TMP/oversized-worker-concurrency.out"

sed 's/^AGENT_RUN_MAX_CONCURRENT_TURNS=2$/AGENT_RUN_MAX_CONCURRENT_TURNS=3/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/oversized-turns.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/oversized-turns-render" \
  "$TEST_TMP/oversized-turns.env" abcdef0123456789 \
  >"$TEST_TMP/oversized-turns.out" 2>&1; then
  echo "render unexpectedly accepted turn concurrency without pool headroom" >&2
  exit 1
fi
grep -q 'AGENT_RUN_MAX_CONCURRENT_TURNS must not exceed the runtime database pool capacity minus four (2)' \
  "$TEST_TMP/oversized-turns.out"

sed 's/^JOBS_API_CONCURRENCY=2$/JOBS_API_CONCURRENCY=3/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/oversized-api-jobs.env"
if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/oversized-api-jobs-render" \
  "$TEST_TMP/oversized-api-jobs.env" abcdef0123456789 \
  >"$TEST_TMP/oversized-api-jobs.out" 2>&1; then
  echo "render unexpectedly accepted API job concurrency without pool headroom" >&2
  exit 1
fi
grep -q 'JOBS_API_CONCURRENCY must not exceed the runtime database pool capacity minus AGENT_RUN_MAX_CONCURRENT_TURNS minus two (2)' \
  "$TEST_TMP/oversized-api-jobs.out"

sed -e 's/^DEPLOYMENT_ENVIRONMENT=staging$/DEPLOYMENT_ENVIRONMENT=production/' \
  -e 's/^LOG_RETENTION_DAYS=90$/LOG_RETENTION_DAYS=400/' \
  -e 's/^CLOUD_SQL_DELETION_PROTECTION=false$/CLOUD_SQL_DELETION_PROTECTION=true/' \
  "$GCP_DIR/.env.example" > "$TEST_TMP/unsafe-production.env"
if "$GCP_DIR/bootstrap.sh" "$TEST_TMP/unsafe-production.env" \
  >"$TEST_TMP/unsafe-production.out" 2>&1; then
  echo "bootstrap unexpectedly accepted production without retained backups" >&2
  exit 1
fi
grep -q 'production requires CLOUD_SQL_RETAIN_BACKUPS_ON_DELETE=true' \
  "$TEST_TMP/unsafe-production.out"

for flag_and_models in ANTHROPIC_VERTEX_AI:ANTHROPIC_VERTEX_MODELS:claude-haiku-5-5 \
  VERTEX_PARTNER_MODELS_ENABLED:VERTEX_PARTNER_MODELS:mistral:mistral-small-2503; do
  IFS=: read -r flag models_var model <<<"$flag_and_models"
  sed "s/^${flag}=false$/${flag}=true/" "$GCP_DIR/.env.example" > "$TEST_TMP/partner.env"
  if "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/partner-render" \
    "$TEST_TMP/partner.env" abcdef0123456789 >"$TEST_TMP/partner.out" 2>&1; then
    echo "deploy unexpectedly accepted $flag=true without $models_var" >&2
    exit 1
  fi
  grep -q "$flag=true requires $models_var" "$TEST_TMP/partner.out"
  printf '\n%s=%s\n' "$models_var" "'[\"$model\"]'" >> "$TEST_TMP/partner.env"
  "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/partner-render" \
    "$TEST_TMP/partner.env" abcdef0123456789
  for manifest in "$TEST_TMP/partner-render/services/praxis-api.yaml" \
    "$TEST_TMP/partner-render/jobs/praxis-worker.yaml"; do
    grep -A1 'name: GOOGLE_VERTEX_AI' "$manifest" | grep -q 'value: "false"'
    grep -A1 "name: $flag" "$manifest" | grep -q 'value: "true"'
    grep -A1 'name: ANTHROPIC_VERTEX_LOCATION' "$manifest" | grep -q 'value: "global"'
    grep -A1 'name: OPENAI_BASE_URL' "$manifest" | grep -q 'value: "https://api.openai.com/v1"'
    grep -A1 'name: VERTEX_PARTNER_MODEL_LOCATIONS' "$manifest" | grep -q 'value: "{}"'
    grep -A1 "name: $models_var\$" "$manifest" | grep -qF "[\\\"$model\\\"]"
  done
  sed "s/^${flag}=false$/${flag}=invalid/" "$GCP_DIR/.env.example" > "$TEST_TMP/invalid-partner.env"
  for script in deploy bootstrap; do
    if (
      if [[ "$script" == deploy ]]; then
        "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/invalid-partner-render" \
          "$TEST_TMP/invalid-partner.env"
      else
        "$GCP_DIR/bootstrap.sh" "$TEST_TMP/invalid-partner.env"
      fi
    ) >"$TEST_TMP/invalid-partner.out" 2>&1; then
      echo "$script unexpectedly accepted an invalid $flag" >&2
      exit 1
    fi
    grep -q "$flag must be true or false" "$TEST_TMP/invalid-partner.out"
  done
done

python3 - "$GCP_DIR/bootstrap.sh" <<'PYTEST'
import itertools
import pathlib
import re
import subprocess
import sys

source = pathlib.Path(sys.argv[1]).read_text()
blocks = re.findall(r'if \[\[ "\$GOOGLE_VERTEX_AI".*?\nfi', source, re.S)
assert len(blocks) == 3
for google, anthropic, partner in itertools.product(("false", "true"), repeat=3):
    setup = (
        f"GOOGLE_VERTEX_AI={google}\nANTHROPIC_VERTEX_AI={anthropic}\n"
        f"VERTEX_PARTNER_MODELS_ENABLED={partner}\n"
        "apis=()\nAPI_SERVICE_ACCOUNT=api\nWORKER_SERVICE_ACCOUNT=worker\n"
        "GCP_PROJECT_ID=test-project\nGCP_PROJECT_NUMBER=123\n"
        "WORKSPACE_BUCKET_PREFIX=praxis-ws\nplan() { echo \"$*\"; }\n"
    )
    result = subprocess.run(
        ["bash", "-c", setup + "\n".join(blocks) + '\nprintf "%s" "${apis[*]}"'],
        check=True, capture_output=True, text=True,
    ).stdout
    enabled = "true" in (google, anthropic, partner)
    assert ("aiplatform.googleapis.com" in result) == enabled
    assert ("compute.googleapis.com" in result) == ("true" in (anthropic, partner))
    assert result.count("--role=roles/aiplatform.user") == (2 if enabled else 0)
    # Chirp 3 transcription runs only where Gemini is on Vertex.
    assert ("speech.googleapis.com" in result) == (google == "true")
    assert result.count("--role=roles/speech.client") == (2 if google == "true" else 0)
    # Only Gemini on Vertex reads by URI, and only from workspace buckets.
    grants = [line for line in result.splitlines() if "storage.objectViewer" in line]
    assert len(grants) == (1 if google == "true" else 0)
    for grant in grants:
        assert "service-123@gcp-sa-aiplatform.iam.gserviceaccount.com" in grant
        assert "startsWith('projects/_/buckets/praxis-ws-')" in grant
PYTEST

if command -v shellcheck >/dev/null 2>&1; then
  shellcheck "$GCP_DIR/bootstrap.sh" "$GCP_DIR/deploy.sh" "$SCRIPT_DIR/test.sh"
else
  echo "shellcheck not installed; run the documented manual command before deployment"
fi

# Override JSON must survive both runtime manifests as the same string value.
cp "$GCP_DIR/.env.example" "$TEST_TMP/model-locations.env"
cat >> "$TEST_TMP/model-locations.env" <<'ENV'
VERTEX_PARTNER_MODEL_LOCATIONS='{"mistral:mistral-small-2503":"europe-west4"}'
ENV
"$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/model-locations-render" \
  "$TEST_TMP/model-locations.env" abcdef0123456789
python3 - "$TEST_TMP/model-locations-render" <<'PY'
import json
import pathlib
import sys
root = pathlib.Path(sys.argv[1])
for name in ("services/praxis-api.yaml", "jobs/praxis-worker.yaml"):
    text = (root / name).read_text()
    scalar = text.split("name: VERTEX_PARTNER_MODEL_LOCATIONS\n", 1)[1].splitlines()[0].strip().removeprefix("value: ")
    assert json.loads(json.loads(scalar)) == {"mistral:mistral-small-2503": "europe-west4"}
    assert "name: VERTEX_PARTNER_LOCATION\n" not in text
PY
for invalid in 'VERTEX_PARTNER_MODEL_LOCATIONS=broken' \
  "VERTEX_PARTNER_MODEL_LOCATIONS='[]'" \
  "VERTEX_PARTNER_MODEL_LOCATIONS='{\"mistral:mistral-small-2503\":2}'" \
  'VERTEX_PARTNER_LOCATION=us-central1'; do
  cp "$GCP_DIR/.env.example" "$TEST_TMP/invalid-location.env"
  printf '\n%s\n' "$invalid" >> "$TEST_TMP/invalid-location.env"
  for script in deploy bootstrap; do
    if (
      if [[ "$script" == deploy ]]; then
        "$GCP_DIR/deploy.sh" --render-only "$TEST_TMP/invalid-location-render" "$TEST_TMP/invalid-location.env"
      else
        "$GCP_DIR/bootstrap.sh" "$TEST_TMP/invalid-location.env"
      fi
    ) > "$TEST_TMP/invalid-location.out" 2>&1; then
      echo "$script unexpectedly accepted invalid model locations" >&2
      exit 1
    fi
    grep -q 'VERTEX_PARTNER_' "$TEST_TMP/invalid-location.out"
  done
done
