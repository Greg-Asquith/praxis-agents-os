# Google Cloud deployment runbook

Use this checklist to create and deploy one Praxis environment on Google Cloud
Run. Every command names its project and region. Keep real environment files
and secret payloads outside Git; the ignored `.local/` directory is suitable.

The `bootstrap.sh` script prints each change and requires you to enter `yes`.
Don't run it in continuous integration (CI). The script generates database
credentials and core application secrets in memory. It writes them directly
to Cloud SQL and Secret Manager without printing or storing them on disk.

For each shell session, set the variables that later commands use:

```bash
ENV_FILE=.local/praxis-staging.env
PROJECT=praxis-example-staging   # = GCP_PROJECT_ID in the env file
REGION=europe-west4              # = GCP_REGION
```

## Prepare each operator machine

- [ ] Install Docker, `gcloud`, `curl`, and Python 3.12+. Docker must be
      running before `make gcp-deploy`.
- [ ] `gcloud auth login` as a human operator. Never download a
      service-account JSON key; never use the default Compute Engine SA.
- [ ] From the repository root, run `make gcp-check` so the scripts and
      manifests validate on this machine before you touch the project.
- [ ] Images build for `linux/amd64`. On an Apple silicon machine the first
      build runs under emulation and is slow, so run the first
      `make gcp-deploy` well before the customer session.
- [ ] The helper syntax is verified against Google Cloud SDK 578.0.0. For a
      later SDK, check each command with `gcloud help COMMAND` before running
      it. Replace `COMMAND` with the `gcloud` command name.

## Create an environment

### 1. Create the project and environment file

- [ ] Create the GCP project and link billing (console or `gcloud` — outside
      bootstrap by design). One project per customer production deployment.
- [ ] Choose a region that supports Cloud Run domain mappings, such as
      `europe-west4`; the example file lists the supported regions. Other
      regions need a load balancer instead, which costs more.
- [ ] `cp deploy/gcp/.env.example $ENV_FILE` and fill **every** value. The
      example file documents each variable, including the model/provider
      settings and public URLs the manifests are rendered from.
- [ ] Keep `ALLOW_SIGNUP=false` for a closed environment and set
      `SUPER_ADMIN_EMAILS` to the email address of the first operator.
- [ ] For a customer production environment, set
      `DEPLOYMENT_ENVIRONMENT=production`, `LOG_RETENTION_DAYS=400`,
      `CLOUD_SQL_DELETION_PROTECTION=true`, and
      `CLOUD_SQL_RETAIN_BACKUPS_ON_DELETE=true`. Bootstrap rejects production
      without them.
- [ ] Keep the example database pool values with `db-f1-micro`. They size the
      API and worker to fit its 22 application connections, counting the one
      notification listener each process holds outside its pools; the deploy
      script rejects concurrency values, including `JOBS_API_CONCURRENCY`, that
      outgrow the pools. Raise the tier before raising any pool size.
- [ ] Keep the example `TRUSTED_PROXY_CIDRS`. It trusts the Cloud Run and
      Google front-end ranges that supply the caller's address. With the wrong
      value every request records the same proxy address, so the login rate
      limit locks out every user together.
- [ ] For each integration in `INTEGRATIONS_ENABLED_PROVIDERS`, add its
      OAuth client ID and client secret to
      `RUNTIME_SECRET_BINDINGS` (the example file shows the Google Ads set).
      Integrations read these values only from the environment, and the
      manifests pass through no other integration settings.
- [ ] For agencies using Meta Ads with **Require App Secret**, bind and seed
      `META_ADS_APP_SECRET=praxis-meta-ads-app-secret` in
      `RUNTIME_SECRET_BINDINGS` with the agency's own app secret.
- [ ] For OAuth-only access, set `EMAIL_AUTH_ENABLED=false`, enable at least
      one login provider, and fill its client ID and `/oauth/callback` redirect
      URI. Add its client secret to `RUNTIME_SECRET_BINDINGS`; for example,
      `GOOGLE_OAUTH_CLIENT_SECRET=praxis-google-oauth-client-secret`.
- [ ] For Microsoft login, add
      `MICROSOFT_AZURE_TENANT_ID=praxis-microsoft-azure-tenant-id` to
      `RUNTIME_SECRET_BINDINGS`. Store the login application's Directory
      (tenant) ID in that secret.
      Seed its secret version before deployment, alongside the client secret.
- [ ] For Microsoft Graph, add
      `MICROSOFT_GRAPH_TENANT=praxis-microsoft-graph-tenant` to
      `RUNTIME_SECRET_BINDINGS` and store the tenant ID in that secret. Client
      IDs and service-specific tenant overrides can also use secret bindings.
      Bound settings need no raw value in the deployment environment file;
      the API and worker receive one Secret Manager reference for each setting.
      Unset service tenant overrides use the shared tenant at runtime.

      We recommend a federated credential (no client secret) for each enabled
      service. Set `OUTLOOK_MAIL_OAUTH_CREDENTIAL`,
      `OUTLOOK_CALENDAR_OAUTH_CREDENTIAL`, `SHAREPOINT_OAUTH_CREDENTIAL`, or
      `MICROSOFT_TEAMS_OAUTH_CREDENTIAL` to `gcp_federated` and add no
      client-secret binding for that service. Its Entra application trusts
      `API_SERVICE_ACCOUNT` and `WORKER_SERVICE_ACCOUNT`, so there is no secret
      to store or rotate. The deploy script rejects `gcp_federated` beside a
      client-secret binding for the same service.

      For a service that uses a client secret, keep the default
      `client_secret` and add its binding:
      `OUTLOOK_MAIL_OAUTH_CLIENT_SECRET=praxis-outlook-mail-oauth-client-secret`,
      `OUTLOOK_CALENDAR_OAUTH_CLIENT_SECRET=praxis-outlook-calendar-oauth-client-secret`,
      `SHAREPOINT_OAUTH_CLIENT_SECRET=praxis-sharepoint-oauth-client-secret`,
      or
      `MICROSOFT_TEAMS_OAUTH_CLIENT_SECRET=praxis-microsoft-teams-oauth-client-secret`.
      For deployments that use raw Microsoft Graph settings, the environment
      file still accepts them. A secret binding takes precedence over a raw
      value for the same setting. These integration secrets stay off the
      migration job unless listed in `MIGRATE_SECRET_ENV_NAMES`.

### 2. Bootstrap

- [ ] `make gcp-bootstrap ENV_FILE=$ENV_FILE` — creates Artifact Registry,
      Cloud SQL (instance, database, and password-backed users), the
      public-assets and platform-private buckets with explicit-origin
      browser-upload CORS (the private bucket also expires
      `platform/media-staging/` objects after one day), Secret
      Manager resources, service accounts and custom roles, the Scheduler
      trigger, and log/audit config.
      It enables the Drive, Sheets, Docs, Slides, and Calendar APIs and each
      one's MCP service (`drivemcp`, `sheetsmcp`, `docsmcp`, `slidesmcp`,
      `calendarmcp`), which Google's hosted Workspace MCP servers need in
      the project that owns the OAuth client.
      It generates and stores the database credentials, database URLs,
      `SECRET_KEY`, and `METRICS_TOKEN`; generated values are redacted from
      previews and never written to disk. Provider and application key-ring
      secrets remain empty for the next step.
      Re-running is safe: unchanged sections are skipped without a prompt.

### 3. Add the remaining secret versions

- [ ] LLM provider keys (created in the provider consoles) for every
      provider bound in `RUNTIME_SECRET_BINDINGS` — paste the key at the
      silent prompt:

```bash
printf 'API key: ' && read -rs KEY && printf '%s' "$KEY" | gcloud secrets versions add praxis-openai-api-key --data-file=- --project=$PROJECT --quiet; unset KEY; echo
printf 'API key: ' && read -rs KEY && printf '%s' "$KEY" | gcloud secrets versions add praxis-anthropic-api-key --data-file=- --project=$PROJECT --quiet; unset KEY; echo
printf 'API key: ' && read -rs KEY && printf '%s' "$KEY" | gcloud secrets versions add praxis-google-api-key --data-file=- --project=$PROJECT --quiet; unset KEY; echo
printf 'API key: ' && read -rs KEY && printf '%s' "$KEY" | gcloud secrets versions add praxis-google-oauth-client-secret --data-file=- --project=$PROJECT --quiet; unset KEY; echo
# seed only the secrets bound in RUNTIME_SECRET_BINDINGS, including each
# enabled login provider's OAuth client-secret binding and every integration
# binding (client IDs and client secrets)
```

      Bootstrap creates every bound secret and grants the API and worker
      access, but it leaves them empty. The API fails to start when a bound
      secret has no version, so seed all of them before step 4.

- [ ] The two application key rings live under hashed secret ids the
      application derives from their logical names (`helpers.py secret-id`
      mirrors that mapping). From anywhere inside the repository, return to
      its root and seed each with one fresh Fernet key. Key generation uses
      only the Python standard library, so the API virtualenv is not required:

```bash
FERNET_KEY=$(python3 -c 'import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())') && printf '%s' "$FERNET_KEY" | gcloud secrets versions add "$(python3 deploy/gcp/helpers.py secret-id application-encryption-keys)" --data-file=- --project=$PROJECT --quiet; unset FERNET_KEY
FERNET_KEY=$(python3 -c 'import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())') && printf '%s' "$FERNET_KEY" | gcloud secrets versions add "$(python3 deploy/gcp/helpers.py secret-id credential-master-key)" --data-file=- --project=$PROJECT --quiet; unset FERNET_KEY
```

      At rotation time the payload becomes a newest-first, comma-separated
      key list (`new,old`) — see the rotation section below.

### 4. Complete the first deployment

- [ ] For Claude or other serverless partner models through Vertex AI,
      complete [model enablement](#enable-serverless-partner-models) in the
      target project before the first inference request.
- [ ] Optional local preview:
      `deploy/gcp/deploy.sh --render-only /tmp/praxis-render $ENV_FILE`
- [ ] `make gcp-deploy ENV_FILE=$ENV_FILE` — builds and pushes the API, web,
      media renderer, data science, and compute images, runs the migration job, then
      creates the services and the worker job.
      A failed migration stops the script before any service is created.
- [ ] Until this first deployment completes, the Scheduler trigger fails every
      minute with `NOT_FOUND` because the deployment creates the
      `praxis-worker` job. These expected failures stop after deployment.

#### Use Vertex AI for model requests

Set `GOOGLE_VERTEX_AI=true` in the environment file, then run bootstrap and
deploy again. Bootstrap enables the Vertex AI API and grants the API and worker
service accounts access through its existing approval prompts. Google model
and embedding usage is billed to `GCP_PROJECT_ID` through Application Default
Credentials. `GOOGLE_VERTEX_LOCATION` defaults to `auto`: the catalog selects
`eu` for every catalogued Gemini chat model except Gemini Helium, which Vertex
serves only from `global` and `us`. Defaults use Gemini 4 Hydrogen in its place.
Embeddings retain their `global` default. Existing environment files with an
explicit `global` value keep that routing; set `auto` to adopt model defaults.
An explicit location must be supported by every Gemini model you use. The
`GOOGLE_API_KEY` binding can be removed from `RUNTIME_SECRET_BINDINGS` when no
other configured feature needs it.

Bootstrap also creates the Vertex AI service agent and grants it
`roles/storage.objectViewer`, conditioned on bucket names starting
`<WORKSPACE_BUCKET_PREFIX>-`, so Gemini can read workspace video by `gs://`
URI. The platform-private bucket can't use that prefix, so the grant never
reaches it.

With `GOOGLE_VERTEX_AI=true`, bootstrap also enables the Speech-to-Text API
and grants the API and worker service accounts `roles/speech.client`, so
`transcribe_video` can use Chirp 3 in the `eu` multi-region. Speech reads the
staged audio from the platform-private bucket as its own service agent, which
can read buckets in the same project.

The catalogue uses the following Vertex locations for Gemini chat models.

| Gemini model | Supported Vertex locations | Automatic default |
|---|---|---|
| [4 Carbon](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/4-carbon) | `global`, `us`, `eu` | `eu` |
| [4 Neon](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/4-neon) | `global`, `us`, `eu` | `eu` |
| [Helium](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/helium) | `global`, `us` | `global` |
| [4 Hydrogen](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/4-hydrogen) | `global`, `us`, `eu` | `eu` |
| [3.8 Flash](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-8-flash) | `global`, `us`, `eu` | `eu` |
| [3.5 Flash-Lite](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-5-flash-lite) | `global`, `us`, `eu` | `eu` |
| [3.1 Flash-Lite](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-1-flash-lite) | `global`, `us`, `eu` | `eu` |

The EU endpoint uses `aiplatform.eu.rep.googleapis.com`. Google's
[multi-region endpoint documentation](https://docs.cloud.google.com/gemini-enterprise-agent-platform/resources/locations#multi-region_endpoints)
describes EU machine-learning processing boundaries. The `global` endpoint
provides no control over processing region. No catalogued Gemini chat model
offers single-country endpoints; `eu` supports Standard PayGo.
These defaults apply to Vertex AI;
the direct Gemini Developer API does not use this location setting. Google
classifiers and `google` progress reviewers use Gemini Decision 2, which
supports `global`, `us`, and `eu`, with `eu` as the automatic default. It is in
Preview on Vertex, without a data residency commitment.

For OpenAI data residency, create the OpenAI project in the region you need and
set `OPENAI_BASE_URL` to its regional host, such as
`https://eu.api.openai.com/v1`. Usage estimates add the 10% that regional
hosts cost for models released on or after 5 March 2026. The default is
`https://api.openai.com/v1`.

Set `ANTHROPIC_VERTEX_AI=true` to route Claude through Vertex with
`ANTHROPIC_VERTEX_LOCATION` (default `global`). Set
`VERTEX_PARTNER_MODELS_ENABLED=true` for cataloged partner chat models. Each
switch requires a JSON list of the models enabled in this project; the
application offers no others:

```bash
ANTHROPIC_VERTEX_MODELS='["claude-haiku-5-5"]'
VERTEX_PARTNER_MODELS='["mistral:mistral-small-2503"]'
```

Both scripts reject a switch set to `true` without its list.
Either switch also makes bootstrap enable Compute Engine: without it, Claude
and partner model quotas stay at zero. Enabling it creates the default Compute
Engine service account, which Praxis doesn't use. Remove any Editor grant it
receives.
Model defaults select `us-east5` for Meta Llama 4, `global` for Muse Ember 1.1
and Grok, and `europe-west4` for Mistral Small. The operator selects the
model; the application selects its supported transport and region. Llama and
Grok use Chat Completions; Muse Ember uses Meta's publisher Responses API;
Mistral Small uses the publisher API.

Defaults prefer European endpoints where Google supports them.
[Mistral Small 3.1 region availability](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/partner-models/mistral/mistral-small-3-1)
lists `europe-west4` and `us-central1`, with European processing described as
multi-region. The managed APIs for
[Llama 4 Scout](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/partner-models/llama/llama4-scout)
and [Llama 4 Maverick](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/partner-models/llama/llama4-maverick)
list only `us-east5`.
[Grok 4.20 region availability](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/partner-models/grok/grok-4-20)
lists only `global` for both variants; that setting does not select a European
region. [Grok 4.7](https://docs.cloud.google.com/gemini/platform/models/partner-models/grok/grok-4-7)
adds a `us` multi-region, which Praxis doesn't support. [Muse Ember 1.1](https://docs.cloud.google.com/gemini/platform/models/partner-models/meta/muse-ember-1-1)
is in Preview and also lists only `global`.

Remove `VERTEX_PARTNER_LOCATION` from existing environment files. The removed
setting causes a migration error. Keep `VERTEX_PARTNER_MODEL_LOCATIONS='{}'`
to use model defaults. To select another supported model location, use a
provider-qualified catalog alias in the optional JSON object:

```bash
VERTEX_PARTNER_MODEL_LOCATIONS='{"mistral:mistral-small-2503":"us-central1"}'
```

The deploy scripts validate JSON shape and encode the same value into the API
and worker manifests. Application startup validates aliases and supported
regions against the model catalog. Requests never switch regions after an error.
Bootstrap enables the Vertex API and grants its role when any Vertex switch is
true. Claude's direct API key is unnecessary on Vertex. Enable selected models
manually before verifying inference.

#### Enable serverless partner models

Model Garden enablement is a manual deployment prerequisite for each selected
partner model in each target project. The bootstrap and deploy scripts do not
enable these models. Enabling the Vertex AI API and granting service-account
access do not complete this step.

1. In Google Cloud Console, select the project used for Vertex requests:
   `GOOGLE_VERTEX_PROJECT`, falling back to `GCP_PROJECT_ID`.
2. In **Model Garden**, open each selected serverless partner model's card,
   including the exact Claude model version. If **Enable** is available,
   click it and complete the model's access and terms flow as the authorized
   operator. Repeat for each environment and each additional model.
   Claude Opus 5.6 also needs
   [data sharing turned on](https://platform.claude.com/docs/en/build-with-claude/claude-models-on-google-cloud/google-managed#data-sharing),
   which gives Anthropic access to prompts and responses. Without it, requests
   return HTTP 403. Use Claude Opus 5.5 if you can't allow that.
3. After deployment, send a small streamed request through Praxis for each
   selected model. Confirm a model response before considering the model
   ready for use; API health alone does not verify model access.

If a request returns a quota error, first verify model enablement in the
request's project. If the error persists after enablement, inspect the quota
named in the response and request an increase if needed. An unenabled Sonnet 5
model returned a quota-exceeded 429 during deployment verification; that status
alone does not establish that an enabled model has exhausted its allowance.

#### Optional: Turn on page speed testing

The `measure_page_speed` agent tool scores pages with Google PageSpeed
Insights on a key in your own project. The API is free; Google sets the
quota. The tool is available only while the deploy has the key. To turn it
on, do the following:

1. In the environment file, set `PAGESPEED_ENABLED=true` and append
   `PAGESPEED_API_KEY=praxis-pagespeed-api-key` to `RUNTIME_SECRET_BINDINGS`.
2. Run bootstrap. It enables the PageSpeed Insights and API Keys APIs. In its
   **PageSpeed API key** section, it creates a key named `praxis-pagespeed`
   restricted to the PageSpeed Insights API, then adds the key string to the
   `praxis-pagespeed-api-key` secret without printing it. A second run changes
   nothing. When a key named `praxis-pagespeed` already exists, the bootstrap
   stops unless that key is restricted to the PageSpeed Insights API alone.
   Running this section needs the API Keys Admin role
   (`roles/serviceusage.apiKeysAdmin`).
3. Deploy again.

If your project manages API keys by hand, set `PAGESPEED_ENABLED=false`, keep
the binding, and create the key and its secret version yourself. The first
command creates a key restricted to the PageSpeed Insights API without
printing its key string, and the second stores the key string in the secret:

```bash
gcloud services api-keys create --display-name=praxis-pagespeed \
  --api-target=service=pagespeedonline.googleapis.com \
  --project=PROJECT_ID --async --no-user-output-enabled
gcloud services api-keys get-key-string KEY_NAME --project=PROJECT_ID \
  --format='value(keyString)' | tr -d '\n' \
  | gcloud secrets versions add praxis-pagespeed-api-key --data-file=- \
    --project=PROJECT_ID
```

Replace the following:

- `PROJECT_ID`: the value of `GCP_PROJECT_ID`.
- `KEY_NAME`: the key's resource name, which
  `gcloud services api-keys list --filter=displayName=praxis-pagespeed`
  returns.

Bootstrap still creates the secret from the binding, but with
`PAGESPEED_ENABLED=false` it doesn't enable the APIs, so enable
`pagespeedonline.googleapis.com` and `apikeys.googleapis.com` first. With the
binding present, the API doesn't start until the secret has a version.

#### Optional: Offer Runway's image and video models

With a Runway API key, agents can generate and edit images and video with
the models Runway sells, such as Seedream 5.5, Ideogram 4.5, Kling 4.5,
Seedance 2.6, and Aleph 2.0, billed to the Runway account. To turn it on, do
the following:

1. In the environment file, append
   `RUNWAY_API_KEY=praxis-runway-api-key` to `RUNTIME_SECRET_BINDINGS`.
2. Run bootstrap, which creates the empty secret and grants access.
3. Add the key, which starts with `key_`, at the silent prompt:

   ```bash
   printf 'API key: ' && read -rs KEY && printf '%s' "$KEY" | gcloud secrets versions add praxis-runway-api-key --data-file=- --project=$PROJECT --quiet; unset KEY; echo
   ```

4. Deploy again with `SERVICES=api`, which also replaces the worker job.

#### Optional: Connect Meta directly (`api.meta.ai`)

To use Meta's Muse models directly through the Meta Model API instead of Vertex
Model Garden, remove any `meta:*` entries from `VERTEX_PARTNER_MODELS`, append
`META_AI_API_KEY=praxis-meta-ai-api-key` to `RUNTIME_SECRET_BINDINGS`, run
bootstrap, add your Meta Model API key to `praxis-meta-ai-api-key`, and
redeploy with `SERVICES=api`.

### 5. Create the first super admin

With `ALLOW_SIGNUP=false`, sign in using the configured Google or Microsoft
provider and the exact verified email in `SUPER_ADMIN_EMAILS`. That OAuth login
creates the first user and personal workspace; every other unknown OAuth user
remains rejected. No password or temporary public-signup window is required.
Listed addresses can't register with a password, even with an invitation, so
every super admin signs in through OAuth.

Complete this step after step 6, because the sign-in flow needs the custom
domains: session cookies don't flow between the `run.app` service URLs.

### 6. Configure public access, domains, and external platforms

The API and web manifests disable the Cloud Run invoker IAM check, so both
services accept public requests as soon as they deploy. If your organization
enforces the `constraints/run.managed.requireInvokerIam` policy, the
deployment fails; remove the `run.googleapis.com/invoker-iam-disabled`
annotation from both service templates and grant `roles/run.invoker` to
`allUsers` instead. The media renderer, data science service, and compute
service already require invoker IAM.

Map the custom domains from the env file (`APP_BASE_URL`, `FRONTEND_URL`)
with Cloud Run domain mappings. They exist only in the regions listed in the
example env file, and Google labels them a preview feature; a global external
Application Load Balancer is the paid alternative when a deployment outgrows
them. Each mapping prints the DNS records to create:

```bash
gcloud beta run domain-mappings create --service=praxis-api --domain=api.DOMAIN --project=$PROJECT --region=$REGION
gcloud beta run domain-mappings create --service=praxis-web --domain=app.DOMAIN --project=$PROJECT --region=$REGION
```

Replace `DOMAIN` with your deployment's domain, such as `example.com`. Create
the printed DNS records right away: certificate issuance starts when the
names resolve and takes from 15 minutes to 24 hours, so do this step first on
deployment day. Watch progress with
`gcloud beta run domain-mappings describe --domain=api.DOMAIN --project=$PROJECT --region=$REGION --format='yaml(status.conditions)'`
until every condition reports `True`.

To turn on artifact share links (`ARTIFACT_SHARING_ENABLED=true`), choose
where they're served from:

- **Separate domain (recommended).** Set `ARTIFACT_ORIGIN` to an HTTPS host
  on a registrable domain other than the app's, outside `COOKIE_DOMAIN`, such
  as `https://usercontent.example.net`. Map that host to `praxis-api` with
  another domain mapping.
- **App domain.** Set `ARTIFACT_ALLOW_APP_DOMAIN=true` and leave
  `ARTIFACT_ORIGIN` empty. Share links use `APP_BASE_URL`, so you don't need
  another domain mapping or certificate. Artifacts stay sandboxed, but a
  hostile shared page sits on your main domain. See
  [security](../../docs/implementation/security.md) for the trade-off.

In-app Artifact and HTML File previews frame pages from the same origin, so the
deploy passes `ARTIFACT_ORIGIN` to the web image as `WEB_ARTIFACT_ORIGIN` for
its `frame-src`. Redeploy `web` after you change `ARTIFACT_ORIGIN`.

- [ ] Register the login OAuth redirect URI (`https://app.DOMAIN/oauth/callback`)
      and integration redirect URI (`INTEGRATIONS_OAUTH_REDIRECT_URI`) in each
      enabled provider's console. For Notion, register the integration redirect
      URI in the public integration settings on `api.notion.com`.

      For Outlook Mail, Outlook Calendar, SharePoint, or Microsoft Teams,
      register the selected Microsoft Entra applications with the repository
      helper. First print the unique numeric ID of the API and worker service
      accounts, using the `API_SERVICE_ACCOUNT` and `WORKER_SERVICE_ACCOUNT`
      addresses from the environment file:

```bash
gcloud iam service-accounts describe praxis-api@$PROJECT.iam.gserviceaccount.com --project=$PROJECT --format='value(uniqueId)'
gcloud iam service-accounts describe praxis-worker@$PROJECT.iam.gserviceaccount.com --project=$PROJECT --format='value(uniqueId)'
```

      Then register the applications with a federated credential for each
      service account:

```bash
deploy/entra/register-apps.sh \
  --redirect-uri https://api.DOMAIN/integrations/oauth/callback \
  --outlook-mail \
  --outlook-calendar \
  --sharepoint \
  --microsoft-teams \
  --federate API_SERVICE_ACCOUNT_ID WORKER_SERVICE_ACCOUNT_ID
```

      Use the exact `INTEGRATIONS_OAUTH_REDIRECT_URI` value for
      `--redirect-uri`. Replace `API_SERVICE_ACCOUNT_ID` and
      `WORKER_SERVICE_ACCOUNT_ID` with the two printed IDs. Copy the printed
      `*_OAUTH_CLIENT_ID` and `*_OAUTH_CREDENTIAL` lines into the deployment
      environment file, then deploy again. A service account that is deleted
      and created again gets a different unique ID, so run the command again
      with the new ID. See
      [Register Microsoft Entra applications](../../docs/guides/microsoft-entra-app-registration.md)
      for client secrets, multi-tenant registration, and the manual
      alternative.

- [ ] If Gmail is enabled, add its scopes to the Google OAuth consent
      screen's data access list: `gmail.readonly`, `gmail.send`, and
      `gmail.compose`. Google classes `gmail.readonly` and `gmail.compose`
      as restricted and `gmail.send` as sensitive. An
      **Internal** consent screen (users in your own Google Workspace
      organisation only) needs no Google review. An **External** app in
      production needs Google's verification, including a security
      assessment, before anyone outside the test-user list can connect.
      A Gmail connection made before `gmail.compose` was requested keeps
      working, and reconnecting grants the new permission.

There is no CI deploy workflow; deploys run from an authenticated operator
machine with `make gcp-deploy ENV_FILE=$ENV_FILE`.

### 7. Verify the environment

- [ ] API healthy: `curl -fsS https://api.DOMAIN/healthz`
      (`/readyz` checks the database; never wire it as a Cloud Run probe).
- [ ] Worker drains cleanly:
      `gcloud run jobs execute praxis-worker --wait --project=$PROJECT --region=$REGION --quiet`
- [ ] Scheduler executions run on `SCHEDULER_SCHEDULE` and exit 0.
- [ ] Jobs people wait for run in the API: upload a document, then read its
      "Generic job completed" log line. `claimed_by` starts with `api:`, and
      `queued_seconds` is under 2.
- [ ] A large brand guide can be read. With OpenAI as
      `BRAND_KIT_EXTRACTION_PROVIDER`, make a Brand Kit from a PDF over 20 MB.
      OpenAI fetches it from the bucket through a signed URL.
- [ ] Client addresses are recorded correctly: sign in with a wrong
      password once, then open **Security events** as the super admin. The
      event must show your public address, not a `169.254.x.x` or
      `130.211.x.x` proxy address. If it shows a proxy address, fix
      `TRUSTED_PROXY_CIDRS` and deploy again before sharing the environment.
- [ ] Sign in through `https://app.DOMAIN`, start a conversation, upload a
      file, and approve one tool call. Each of these exercises the API,
      Cloud SQL, the workspace bucket, and signed URLs end to end.
- [ ] Upload a short video to **Files**. It shows as processing, then as
      ready with its duration, which confirms the media renderer and its
      invoker grant work end to end.
- [ ] Documents and datasets run in the compute service: upload a Word file and
      ask an agent about it. Its page is read, and `praxis-compute` logs
      `renderer ready` for the instance that started. Leave the service idle
      until it has no instances, then ask again and time the answer. If the
      service takes over 10 seconds to start, report it before you share the
      environment.
- [ ] A large table loads: upload a CSV File of about 100 MB and ask an agent to
      load it as a dataset. If it stops at the time limit, raise
      `AGENT_DATASET_TIMEOUT_SECONDS` and deploy again.
- [ ] Read the peak memory of `praxis-api` and the `praxis-worker` job in Cloud
      Monitoring after a day of use. See [Script interpreters](#script-interpreters)
      before you lower `API_MEMORY` or `JOB_MEMORY`.
- [ ] Public-assets bucket: a representative object is anonymously readable
      while listing and anonymous writes fail. (The bucket holds only
      application-owned avatars/icons under `users/` and `workspaces/`;
      workspace buckets are separate and private.)

- [ ] Platform-private bucket: anonymous reads, listing, and writes fail.
      Read-back output shows public-access prevention, uniform access,
      versioning, 30-day soft delete, and only configured CORS origins.

## Deploy a change

For execution-owner or durable approval metadata changes, use a reviewed
maintenance window before the ordinary deployment sequence. Stop all old API
instances and worker executions, preserve parked approvals, and replace both
with compatible versions before restoring admission. The helper replaces
services sequentially and does not manage that pause. A zero traffic allocation
alone does not prove old instances stopped.

After new owner, reservation, batch, or effective-budget metadata is written,
the previous backend revision is not a safe rollback target. Use a reviewed
metadata-compatible repair build with admission stopped. Preserve approval and
effect evidence. The generic traffic rollback commands below apply only when
the previous revision is compatible with persisted metadata.

- [ ] If the change adds a Vertex partner model or changes the Vertex project,
      complete [model enablement](#enable-serverless-partner-models) for that
      model and project, then verify inference after deployment.
- [ ] `make gcp-deploy ENV_FILE=$ENV_FILE` — builds and pushes the five
      images tagged with the git SHA (override via `GIT_SHA=...`), replaces
      and waits for the migration job, then replaces the media renderer, data
      science service, compute service, API, web, and worker.
      A failed migration stops the script before any serving revision
      changes. Re-running the same SHA is safe.
- [ ] To build and deploy only some services, pass `SERVICES` as a
      comma-separated list of `api`, `web`, `media-renderer`,
      `data-science`, and `compute`, for example
      `make gcp-deploy ENV_FILE=$ENV_FILE SERVICES=api,web`. `api` also runs
      the migration job and replaces the worker job, which share its image.
      Services left out keep their current revision, so include
      `media-renderer`, `data-science`, or `compute` when the change touches
      `apps/isolation-driver` or those apps. Include `compute` with `api` when
      the change touches `apps/api/services/documents` or
      `apps/api/services/datasets`, because its image holds that worker code.
- [ ] If the environment has no `praxis-compute` service, run `make gcp-bootstrap`
      first to create its service account, and include `compute` in the
      deployment. The script refuses to deploy `api` without the service.
- [ ] If the migration failed: do not deploy the services. Inspect the
      failed execution, fix the forward migration, rerun the same SHA.
      Never roll the shared schema backward to match an old container.
- [ ] Rollback: the deploy prints the prior ready revisions and literal
      rollback commands, equivalent to:

```bash
gcloud run services update-traffic praxis-api --to-revisions=PREVIOUS_REVISION=100 --project=$PROJECT --region=$REGION --quiet
gcloud run services update-traffic praxis-web --to-revisions=PREVIOUS_REVISION=100 --project=$PROJECT --region=$REGION --quiet
```

- [ ] Crash-on-boot triage:

```bash
gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="praxis-api"' --limit=20 --project=$PROJECT --format=json --quiet
```

## Media renderer

`praxis-media-renderer` is a Cloud Run service that cuts and encodes video. The
API and worker call it with a short-lived signed URL for each input and output
object. `make gcp-deploy` builds its image from `apps/media-renderer`, with the shared
`apps/isolation-driver` as a named build context, deploys it
before the API and worker, and passes them `MEDIA_RENDERER_URL`, the service's
stable `https://praxis-media-renderer-PROJECT_NUMBER.REGION.run.app` address.

- **Identity:** it runs as `praxis-media-renderer@PROJECT.iam.gserviceaccount.com`
  (`MEDIA_RENDERER_SERVICE_ACCOUNT`). Bootstrap creates the account and grants
  it no IAM roles. The service has no secrets, no Cloud SQL connection, and no
  application settings beyond its `RENDERER_*` limits. It fetches only
  `https://storage.googleapis.com/` URLs.
- **Access:** this deployment has no VPC, so `internal` ingress would block the
  API. The service uses ingress `all` with invoker IAM required; the
  `invoker-iam-disabled` annotation is absent. The deploy script grants
  `roles/run.invoker` on this service to the API and worker accounts only, then
  reads the policy back and stops if any other member holds the role. The API
  and worker authenticate with a Google ID token, the default
  `MEDIA_RENDERER_AUTH=google_id_token`.
- **Sizing:** one render per instance (`containerConcurrency: 1`), 4 vCPU and
  16 GiB by default, scaling from zero to `MEDIA_RENDERER_MAX_INSTANCES`
  (default 3). Cloud Run counts the instance's temporary files against its
  memory, so `MEDIA_RENDERER_MEMORY` must cover `MAX_FILE_SIZE_SOURCE_VIDEO`
  (4 GiB), `MEDIA_RENDERER_MAX_OUTPUT_BYTES` (2 GiB), and
  `MEDIA_RENDERER_CHILD_MEMORY_BYTES` (8 GiB) together; the deploy script
  refuses a smaller value. The request timeout is
  `MEDIA_RENDERER_TIMEOUT_SECONDS` plus 60 seconds (default 960).
- **Cost:** it bills per request and scales to zero. A three-minute cut at
  4 vCPU and 16 GiB costs about $0.03.
- **Staging objects:** the platform-private bucket deletes objects under
  `platform/media-staging/` one day after creation and removes their
  noncurrent versions a day later. Bootstrap merges this rule into the bucket's
  existing lifecycle rules. The bucket's 30-day soft delete still applies.

## Data science service

`praxis-data-science` is a Cloud Run service that runs CPU forecasting with
Timestral 123M for the `forecast_series` tool. The deploy passes the API and
worker its URL as `DATA_SCIENCE_URL`, with `DATA_SCIENCE_TIMEOUT_SECONDS` and
the tool's limits (`FORECAST_MAX_HISTORY_POINTS`, `FORECAST_MAX_HORIZON`,
`FORECAST_MAX_COVARIATES`, checked against the API's bounds). They
authenticate with a Google ID token. `make gcp-deploy` builds its image
from `apps/data-science`, with `apps/isolation-driver` as a named build
context, and deploys it before the API and worker at its stable
`https://praxis-data-science-PROJECT_NUMBER.REGION.run.app` address. See
[Data science service](../../docs/implementation/data-science-service.md).

- **Identity:** it runs as `praxis-data-science@PROJECT.iam.gserviceaccount.com`
  (`DATA_SCIENCE_SERVICE_ACCOUNT`). Bootstrap creates the account and grants
  it no IAM roles. It has no secrets, no Cloud SQL connection, and no URL it
  may fetch: series travel inline in the request, and the manifest sets no
  `RENDERER_ALLOWED_URL_PREFIXES`.
- **Access:** the same as the media renderer. Ingress is `all` with invoker
  IAM required, and the deploy grants `roles/run.invoker` to the API and
  worker accounts only, then reads the policy back.
- **Sizing:** one forecast per instance, 2 vCPU and 4 GiB by default, startup
  CPU boost, scaling from zero to `DATA_SCIENCE_MAX_INSTANCES` (default 3).
  `DATA_SCIENCE_MEMORY` must cover `DATA_SCIENCE_CHILD_MEMORY_BYTES` (3 GiB)
  plus 512 MiB; the deploy script refuses a smaller value. The request
  timeout is `DATA_SCIENCE_TIMEOUT_SECONDS` (default 300) plus 60 seconds.
- **Start-up:** the service imports PyTorch and runs one forecast in an
  isolated child before it listens, so the startup probe allows three minutes.
- **Licence:** the image ships the Timestral weights' Modified MIT licence.
  Its rights don't apply to a company whose consolidated monthly revenue was
  over $20M the previous month.

## Worker schedule

`SCHEDULER_SCHEDULE` sets how often the worker job starts. The API runs the jobs
people wait for, such as File processing, new connections, brand guides, and mail
merges. The schedule therefore sets the longest delay for:

- Scheduled agent runs.
- Recurring work, such as clean-up, rediscovery, and synced folder checks.
- Recovery: a job whose API instance stopped without returning it, or a job
  queued while no API instance is up.

The example starts the worker every minute. A longer interval, such as
`*/5 * * * *`, costs less. With `JOBS_API_CONCURRENCY=0`, every job waits for the
schedule.

## Compute service

`praxis-compute` is a Cloud Run service that reads, edits, and converts
documents, and loads and queries conversation datasets. The API and worker send
it all of that work, and hold no document or dataset process of their own. The
deploy passes them its URL as `COMPUTE_URL`, the stable
`https://praxis-compute-PROJECT_NUMBER.REGION.run.app` address, and they
authenticate with a Google ID token. `make gcp-deploy` builds its image from
`apps/compute`, with `apps/isolation-driver` and `apps/api` as named build
contexts, and deploys it before the API and worker. See
[Compute service](../../docs/implementation/compute-service.md).

- **Identity:** it runs as `praxis-compute@PROJECT.iam.gserviceaccount.com`
  (`COMPUTE_SERVICE_ACCOUNT`). Bootstrap creates the account and grants it no
  IAM roles, so it has no storage permission of its own. It has no secrets and
  no Cloud SQL connection. It fetches only signed URLs for the workspace buckets
  (`WORKSPACE_BUCKET_PREFIX-`) and the platform-private bucket.
- **Access:** the same as the media renderer. Ingress is `all` with invoker
  IAM required, and the deploy grants `roles/run.invoker` to the API and
  worker accounts only, then reads the policy back.
- **Scaling:** one call per instance (`containerConcurrency: 1`), from zero to
  `COMPUTE_MAX_INSTANCES`. Unused instances cost nothing, so the default is
  high enough that people don't meet it in normal use. When every instance is in
  use, the API waits and tries again before it reports that the work is busy.
- **Memory:** Cloud Run counts temporary files against memory, so
  `COMPUTE_MEMORY` must cover `COMPUTE_CHILD_MEMORY_BYTES` plus 256 MiB, and the
  larger of two file totals. A query reads up to
  `AGENT_DATASET_MAX_CONVERSATION_BYTES`. A load or an edit reads up to 100 MiB and
  writes up to `COMPUTE_MAX_OUTPUT_BYTES`. The deploy script refuses a smaller
  value.
- **What fits in 2 GiB:** a 104 MiB JSON load needed almost all of the child's
  memory in a local test. A CSV or workbook is written out as rows that repeat the
  column names, so a wide one can pass `COMPUTE_MAX_OUTPUT_BYTES` even when the
  file itself is small. Both fail with a message to use fewer rows or columns. To
  load larger tables, raise `COMPUTE_MEMORY` with those two settings.
- **Cost:** it bills per request and scales to zero. The largest loads took as long
  on 2 vCPU as on 1 in a local test, so the default is 1.
- **Timeout:** the service accepts the longer of `DOCUMENT_TOOLS_TIMEOUT_SECONDS`
  and `AGENT_DATASET_TIMEOUT_SECONDS`. The Cloud Run request timeout is 60
  seconds more.

These settings apply to the service, except the timeouts, which the API and
worker send with each call:

| Variable | Default | Limit |
|---|---|---|
| `COMPUTE_MAX_INSTANCES` | 20 | Calls that run at once |
| `COMPUTE_CPU` | 1 | vCPUs for one instance |
| `COMPUTE_MEMORY` | 2Gi | Memory for one instance |
| `COMPUTE_CHILD_MEMORY_BYTES` | 1342177280 (1.25 GiB) | Memory for one dataset call |
| `COMPUTE_MAX_OUTPUT_BYTES` | 402653184 (384 MiB) | Largest file one call writes, including its temporary files |
| `DOCUMENT_TOOLS_TIMEOUT_SECONDS` | 60 (1-900) | Time for one document call, in whole seconds |
| `DOCUMENT_TOOLS_WORKER_MEMORY_BYTES` | 805306368 (768 MiB; at least 256 MiB, at most `COMPUTE_CHILD_MEMORY_BYTES`) | Memory for one document call |
| `DOCUMENT_TOOLS_MAX_ZIP_ENTRIES` | 5000 | Parts in one Office file |
| `DOCUMENT_TOOLS_MAX_UNCOMPRESSED_BYTES` | 209715200 (200 MiB) | Uncompressed size of one Office file |
| `DOCUMENT_TOOLS_MAX_COMPRESSION_RATIO` | 100 | Compression ratio of one large part |
| `AGENT_DATASET_TIMEOUT_SECONDS` | 30 (1-900) | Time for one load or query, in whole seconds |
| `AGENT_DATASET_MEMORY_MAX_MB` | 256 (at least 32) | DuckDB memory for one call, in MiB |
| `AGENT_DATASET_THREADS` | 2 | DuckDB threads for one call |

## Conversation datasets

The API and the worker decide what to save as a dataset and how long to keep it.
The deploy script checks these settings against the API's bounds, and each one
applies to both:

| Variable | Default | Limit |
|---|---|---|
| `AGENT_DATASET_AUTO_SAVE_BYTES` | 1048576 (below 12 MiB) | Report size above which a script gets a dataset |
| `AGENT_DATASET_QUERY_MAX_ROWS` | 5000 | Rows one query returns |
| `AGENT_DATASET_QUERY_MAX_BYTES` | 2097152 (below 12 MiB) | JSON bytes one query returns |
| `AGENT_DATASET_TTL_DAYS` | 7 | Days before a dataset expires |
| `AGENT_DATASET_MAX_PER_CONVERSATION` | 25 (1-100) | Datasets in one conversation |
| `AGENT_DATASET_MAX_CONVERSATION_BYTES` | 262144000 (250 MiB) | Parquet bytes in one conversation |

## Script interpreters

Scripts that agents write run in the API and worker, not in the compute service.
Each API instance and worker execution keeps up to `AGENT_CODE_MODE_POOL_SIZE`
interpreters, each limited to `AGENT_CODE_MODE_MEMORY_MAX_BYTES`. The deploy
script refuses an `API_MEMORY` or `JOB_MEMORY` smaller than the interpreters'
total plus 256 MiB.

| Variable | Default | Applies to |
|---|---|---|
| `AGENT_CODE_MODE_POOL_SIZE` | 2 | API and worker |
| `AGENT_CODE_MODE_MEMORY_MAX_BYTES` | 268435456 (256 MiB) | API and worker |

The defaults need 768 MiB. Keep `API_MEMORY` at 1 GiB until you have read its peak
in Cloud Monitoring. In a local test, an idle API used 207 MiB, and 582 MiB with
two scripts holding large values. At 768 MiB, that leaves about 50 MiB for agent
turns and background jobs if both scripts reach their limit.

The Gemini API takes a brand guide inline, so a 50 MB PDF needs about 256 MiB
more in the API. With `BRAND_KIT_EXTRACTION_PROVIDER=google` and
`GOOGLE_VERTEX_AI=false`, the deploy script also counts that for each guide the
API can read at once. OpenAI and Gemini on Vertex fetch a large PDF from storage.

## Rotate secrets and keys

Rotate application and credential root keys annually. Rotate provider
credentials at least every 90 days where supported. Rotate any credential
immediately if you suspect exposure. Adding a Secret Manager version alone
doesn't complete rotation. Each value has a convergence path:

- `SECRET_KEY`: add the new version and deploy; signed transient/CSRF tokens
  are invalidated. In an emergency rotation, also purge database-backed
  sessions as part of the incident procedure.
- Credential root: publish `new,old`, deploy, run
  `integrations.rotate_credential_encryption`, prove no live stale
  `encryption_key_id`, then publish only `new` and deploy again.
- Application encryption: publish `new,old`, run
  `python -m bin.application_encryption converge`, then
  `python -m bin.application_encryption check` until `stale` and
  `undecryptable` are both zero. Remove `old`, redeploy, check again.
  OAuth browser-binding cookies are not rewritten; let their normal expiry
  pass before removing the old key. The
  [backend rotation guide](../../apps/api/README.md#rotate-application-encryption-keys)
  explains the complete converge, check, remove, and re-check sequence.

## Test backup restoration

Each quarter and before production use, restore into an isolated, approved
rehearsal instance. An enabled backup doesn't prove that you can recover data:

```bash
gcloud sql backups list --instance=praxis-postgres --limit=20 --project=$PROJECT --format=json --quiet
gcloud sql backups restore BACKUP_ID --backup-instance=praxis-postgres --restore-instance=ISOLATED_RESTORE_INSTANCE --project=$PROJECT --quiet
```

Record the backup id/time, achieved RPO/RTO, migration result, and a
representative conversation/file flow. Customer offboarding is intentionally
not automated: require a separately approved, two-person procedure before
destroying an environment or its backups.

## Verify local helpers

From the repository root, run the deployment checks and ShellCheck:

```bash
make gcp-check
shellcheck deploy/gcp/bootstrap.sh deploy/gcp/deploy.sh deploy/gcp/tests/test.sh
```

`make gcp-check` runs Bash syntax checks, helper tests, a render-only pass,
manifest type assertions, and a missing-variable failure test. Shellcheck is
an operator/CI tool, not a repository dependency.
