# Register Microsoft Entra applications

Praxis uses a separate Microsoft Entra application for Outlook Mail, Outlook
Calendar, SharePoint, and Microsoft Teams. It also keeps these applications
separate from the
Microsoft application used for login single sign-on (SSO). This separation
lets you add or remove one Microsoft service without changing the others.

Each application proves its identity to Microsoft in one of two ways:

- **Federated credential.** The application trusts the Google Cloud service
  accounts that run the Praxis API and worker, so there is no client secret
  to store or rotate. We recommend it for every deployment on Google Cloud.
  Microsoft calls this workload identity federation.
- **Client secret.** The application has a secret that expires after at most
  24 months. Local development needs it, because a federated credential
  works only on Google Cloud.

## Register applications with a federated credential

For a deployment on Google Cloud, register each application with a federated
credential. You need Azure CLI 2.77.0 or later, Python 3, the `gcloud` CLI,
and a tenant role that can manage applications and grant administrator
consent. The deployment's API and worker service accounts must already exist.

1. Print the unique numeric ID of each service account. Entra matches this
   ID, not the service account's email address:

   ```bash
   gcloud iam service-accounts describe API_SERVICE_ACCOUNT \
     --format='value(uniqueId)'
   gcloud iam service-accounts describe WORKER_SERVICE_ACCOUNT \
     --format='value(uniqueId)'
   ```

   Replace `API_SERVICE_ACCOUNT` and `WORKER_SERVICE_ACCOUNT` with the email
   addresses that have the same names in the deployment environment file.

2. Sign in to the tenant that owns the applications:

   ```bash
   az login --tenant YOUR_TENANT_ID
   ```

3. Register the services you plan to enable. Set `--redirect-uri` to the exact
   `INTEGRATIONS_OAUTH_REDIRECT_URI` value:

   ```bash
   deploy/entra/register-apps.sh \
     --redirect-uri https://api.example.com/integrations/oauth/callback \
     --outlook-mail \
     --outlook-calendar \
     --sharepoint \
     --microsoft-teams \
     --federate API_SERVICE_ACCOUNT_ID WORKER_SERVICE_ACCOUNT_ID
   ```

   Replace `API_SERVICE_ACCOUNT_ID` and `WORKER_SERVICE_ACCOUNT_ID` with the
   two IDs from step 1. The script shows every proposed change and waits for
   you to type `yes`. On each application it adds two federated credentials,
   `praxis-api` and `praxis-worker`, and creates no client secret.

4. Copy each printed `<PREFIX>_OAUTH_CLIENT_ID` and
   `<PREFIX>_OAUTH_CREDENTIAL=gcp_federated` line into the deployment
   environment file. Store the printed `MICROSOFT_GRAPH_TENANT` value with
   the application settings. Leave each service's `*_OAUTH_TENANT` blank
   unless that application belongs to a different tenant.

5. Remove any `<PREFIX>_OAUTH_CLIENT_SECRET` binding for these services from
   the deployment. Praxis refuses to start with a federated credential and a
   client secret for the same service.

6. Add the selected provider keys to `INTEGRATIONS_ENABLED_PROVIDERS`. The keys
   are `outlook_mail`, `outlook_calendar`, `sharepoint`, and `microsoft_teams`.
   Then deploy.

A second run compares each federated credential before making changes. If you
delete a service account and create it again, Google gives it a different
unique ID. Run the command again with the new ID so the script updates the
credential; until then, Microsoft sign-in and token refresh fail for that
process.

If an application had a client secret before, delete the secret under
**Certificates & secrets** once people can connect.

## Register applications with a client secret

For local development, or a deployment outside Google Cloud, run the script
without `--federate`. You need Azure CLI 2.77.0 or later, Python 3, and a
tenant role that can manage applications and grant administrator consent.

1. Sign in to the tenant that owns the applications:

   ```bash
   az login --tenant YOUR_TENANT_ID
   ```

2. Register the services you plan to enable. Set `--redirect-uri` to the exact
   `INTEGRATIONS_OAUTH_REDIRECT_URI` value:

   ```bash
   deploy/entra/register-apps.sh \
     --redirect-uri https://api.example.com/integrations/oauth/callback \
     --outlook-mail \
     --outlook-calendar \
     --sharepoint \
     --microsoft-teams
   ```

   The script shows every proposed change and waits for you to type `yes`. It
   creates a 12-month client secret only when an application has no active
   secret. Use `--secret-months N` to select a lifetime from 1 to 24 months.
   The secret appears once in the terminal and isn't written to disk.

3. Store each printed client ID and secret in the deployment's secret manager.
   Store the printed `MICROSOFT_GRAPH_TENANT` value with the application
   settings. Leave each service's `*_OAUTH_TENANT` blank unless that application
   belongs to a different tenant.

4. Add the selected provider keys to `INTEGRATIONS_ENABLED_PROVIDERS`. The keys
   are `outlook_mail`, `outlook_calendar`, `sharepoint`, and `microsoft_teams`.

5. Record each client secret's expiry date in your operations calendar.

## Permissions and consent

With either credential, the script sets each application's permissions to the
service's exact declared set. A second run compares the application before
making changes. When you add a permission, rerun the script, grant consent, and
deploy the matching code. Reconnect accounts that need the added permission so
Praxis records the updated grant.

For shared Outlook mailboxes, add the delegated Microsoft Graph permission
`Mail.Read.Shared` to the **Outlook Mail** application. Grant consent and
reconnect the primary Microsoft account in Praxis. The account must already
have access to the shared Inbox in Exchange. Praxis requests no shared write
or send permissions. See [Add a shared Outlook mailbox](../implementation/integrations/microsoft-graph.md#add-a-shared-outlook-mailbox).

For SharePoint writes, grant administrator consent for `Files.ReadWrite.All`
and `Sites.ReadWrite.All` before deploying code that requests them. Reconnect
SharePoint and refresh its libraries to enable writes. Connections missing
either write permission retain read-only libraries. Writes also require your
SharePoint account to have access to the destination and require approval in
Praxis. The permissions remain delegated to the signed-in account.

## Prepare the tenant for Microsoft Teams

Microsoft Teams requests read permissions only: `Calendars.Read`,
`OnlineMeetings.Read`, `OnlineMeetingTranscript.Read.All`, and
`OnlineMeetingArtifact.Read.All`. They stay delegated, so each person reads
only the meetings Microsoft already lets them read. The transcript permission
needs administrator consent, which the script grants in a single-tenant
deployment.

Transcripts also depend on two Teams meeting settings that a Teams
administrator changes in Teams PowerShell. Connecting works without them:

1. To let applications read transcripts through Microsoft Graph, turn on
   Graph transcript access:

   ```powershell
   Set-CsTeamsMeetingConfiguration -EnableGraphTranscriptAccess $true
   ```

2. To include speaker names in transcripts, turn on attributed transcripts:

   ```powershell
   Set-CsTeamsMeetingConfiguration -EnableAttributedTranscripts $true
   ```

With both settings on, agents list a person's Teams meetings, read a
meeting's transcript, and find text in it. Until the first setting is on,
those tools report which setting to change. Teams can keep refusing transcript
requests for a while after the setting is turned on, so try again later before
checking anything else.

Attendance needs neither setting. Agents say who attended a meeting from the
attendance report Teams makes when the meeting ends. Teams makes one only when
attendance reports are turned on for the meeting, and usually shares it only
with the organiser or a co-organiser.

## Optional: restrict who can connect

To keep unassigned or guest accounts from connecting, turn on **Assignment
required** for each enterprise application and assign the allowed people or
groups. If sign-in reports an approval or assignment problem, ask the tenant
administrator to finish this configuration.

Conditional Access policies continue to apply to each application.

## Register applications for several organizations

For a hosted deployment that serves several Microsoft Entra organizations, add
`--multi-tenant` to the registration command. The script sets
`MICROSOFT_GRAPH_TENANT=organizations` and doesn't grant consent in the
operator's tenant.

Complete publisher verification before offering the applications to another
organization. Then send each customer's administrator a consent URL for each
application:

```text
https://login.microsoftonline.com/organizations/v2.0/adminconsent?client_id=CLIENT_ID&scope=SCOPES&redirect_uri=REDIRECT_URI
```

Replace `SCOPES` with that application's space-separated scope set. The callback
confirms successful administrator consent and directs the administrator back to
the integrations page. Praxis never uses a callback `tenant` parameter as an
identity claim.

## Optional: register applications in the Entra admin center

If you can't run the Azure CLI, create one application for each service in the
Microsoft Entra admin center.

1. In **Identity > Applications > App registrations**, click **New
   registration**.

2. Name the application `Praxis Agents — Outlook Mail`, `Praxis Agents —
   Outlook Calendar`, `Praxis Agents — SharePoint`, or `Praxis Agents —
   Microsoft Teams`.

3. For a single-tenant deployment, select **Accounts in this organizational
   directory only**. For a hosted multi-tenant deployment, select **Accounts in
   any organizational directory**.

4. Under **Redirect URI**, select **Web** and enter the exact
   `INTEGRATIONS_OAUTH_REDIRECT_URI` value.

5. Under **API permissions**, add only the selected application's delegated
   Microsoft Graph permissions:

   - Outlook Mail: `openid`, `profile`, `email`, `offline_access`, `User.Read`,
     `Mail.ReadWrite`, `Mail.Read.Shared`, `Mail.Send`, `MailboxSettings.Read`, and
     `People.Read`.
   - Outlook Calendar: `openid`, `profile`, `email`, `offline_access`,
     `User.Read`, `Calendars.ReadWrite`, `Calendars.Read.Shared`,
     `MailboxSettings.Read`, and `People.Read`.
   - SharePoint: `openid`, `profile`, `email`, `offline_access`, `User.Read`,
     `Files.Read.All`, `Sites.Read.All`, `Files.ReadWrite.All`, and
     `Sites.ReadWrite.All`.
   - Microsoft Teams: `openid`, `profile`, `email`, `offline_access`,
     `User.Read`, `Calendars.Read`, `OnlineMeetings.Read`,
     `OnlineMeetingTranscript.Read.All`, and `OnlineMeetingArtifact.Read.All`.

6. For a single-tenant deployment, click **Grant admin consent for
   TENANT_NAME**.

7. Under **Certificates & secrets**, add the application's credential:

   - For a federated credential, click **Federated credentials > Add
     credential** and select **Other issuer**. Set **Issuer** to
     `https://accounts.google.com`, **Subject identifier** to the API service
     account's unique numeric ID, **Name** to `praxis-api`, and **Audience**
     to `api://AzureADTokenExchange`. Add a second credential named
     `praxis-worker` for the worker service account.
   - For a client secret, create one and store its value immediately. Entra
     doesn't show the value again.

8. Copy the application ID into the matching `<PREFIX>_OAUTH_CLIENT_ID`
   setting. For a federated credential, set
   `<PREFIX>_OAUTH_CREDENTIAL=gcp_federated`. For a client secret, set
   `<PREFIX>_OAUTH_CLIENT_SECRET`. Set `MICROSOFT_GRAPH_TENANT` to the tenant
   ID, verified domain, or `organizations`.

To remove access outside Praxis, go to [My Apps](https://myapps.microsoft.com),
open the application, and revoke its permissions.
