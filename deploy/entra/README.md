# Register Microsoft Entra applications

Use `register-apps.sh` to register isolated applications for Outlook Mail,
Outlook Calendar, SharePoint, and Microsoft Teams. The script was verified
against Azure CLI 2.77.0.

The script requires `az`, Python 3, an active Azure CLI session, and permission to
manage applications and grant administrator consent in the tenant. It prints
each change and requires you to type `yes` before applying it.

For a deployment on Google Cloud, add
`--federate API_SERVICE_ACCOUNT_ID WORKER_SERVICE_ACCOUNT_ID`. Each
application then trusts the two Cloud Run service accounts through federated
identity credentials named `praxis-api` and `praxis-worker` (Microsoft calls
this workload identity federation), and the script creates no client secret.
Without the option, the script creates a client secret, which local
development needs.

Microsoft Teams (`--microsoft-teams`) also depends on two tenant settings that
a Teams administrator changes in Teams PowerShell. Transcript requests fail
until Graph transcript access is on, and transcripts carry speaker names only
with attributed transcripts on. The script doesn't change them, because they
apply to every app in the tenant. It prints the commands when it finishes:

```powershell
Set-CsTeamsMeetingConfiguration -EnableGraphTranscriptAccess $true
Set-CsTeamsMeetingConfiguration -EnableAttributedTranscripts $true
```

For the full setup and the manual alternative, see
[Register Microsoft Entra applications](../../docs/guides/microsoft-entra-app-registration.md).
