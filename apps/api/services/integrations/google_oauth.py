# apps/api/services/integrations/google_oauth.py

"""OAuth endpoints and wire behaviour shared by every Google provider package."""

from pydantic import SecretStr

from services.integrations.plugin import OAuthClientConfig, OAuthProtocol

GOOGLE_AUTHORIZATION_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_OAUTH_ACCESS_URL = "https://myaccount.google.com/connections"

# Google revokes a grant for every client in the Cloud project, so a disconnect stays local.
GOOGLE_OAUTH_PROTOCOL = OAuthProtocol(
    identity_source="google_userinfo",
    revoke_token="none",  # noqa: S106 - protocol enum, not a credential
)


def google_oauth_config(client_id: str, client_secret: SecretStr) -> OAuthClientConfig:
    """Creates a Google OAuth configuration for one provider's own client.

    Args:
        client_id: The provider's Google OAuth client ID.
        client_secret: The provider's Google OAuth client secret.

    Returns:
        The configuration with Google's endpoints and no remote revocation.
    """
    return OAuthClientConfig(
        client_id=client_id,
        client_secret=client_secret,
        authorization_url=GOOGLE_AUTHORIZATION_URL,
        token_url=GOOGLE_TOKEN_URL,
        protocol=GOOGLE_OAUTH_PROTOCOL,
    )
