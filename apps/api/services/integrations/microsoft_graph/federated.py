# apps/api/services/integrations/microsoft_graph/federated.py

"""Client assertions for Entra applications that trust a Google Cloud service account."""

from core.cloud_identity import GcpIdTokenUnavailableError, fetch_gcp_id_token
from core.exceptions.integration import IntegrationCredentialUnavailableError

# The audience Entra requires on a federated credential's token.
ENTRA_TOKEN_EXCHANGE_AUDIENCE = "api://AzureADTokenExchange"


async def fetch_entra_client_assertion() -> str:
    """Returns a fresh Google ID token that Entra accepts in place of a client secret.

    Raises:
        IntegrationCredentialUnavailableError: If Google gives no token. The
            message carries no token text.
    """
    try:
        return await fetch_gcp_id_token(ENTRA_TOKEN_EXCHANGE_AUDIENCE)
    except GcpIdTokenUnavailableError as exc:
        raise IntegrationCredentialUnavailableError(
            "Google didn't issue the identity token that Microsoft sign-in needs",
            operation="oauth_client_assertion",
        ) from exc
