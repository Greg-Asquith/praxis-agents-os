# apps/api/services/integrations/google_oauth.py

"""OAuth endpoints and wire behaviour shared by every Google provider package."""

from typing import Any

from pydantic import SecretStr

from services.integrations.plugin import OAuthClientConfig, OAuthProtocol

GOOGLE_AUTHORIZATION_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_OAUTH_ACCESS_URL = "https://myaccount.google.com/connections"

_CLIENT_REJECTED_ERRORS = frozenset({"invalid_client", "unauthorized_client"})


def classify_google_token_error(payload: dict[str, Any]) -> str | None:
    """Maps a Google token error to a stable reason, never keeping Google's description.

    Args:
        payload: The JSON body of Google's token endpoint error response.

    Returns:
        The reason code, or None when the error isn't one Google documents for sign-ins.
    """
    error = payload.get("error")
    if error == "invalid_grant":
        if payload.get("error_subtype") == "invalid_rapt":
            return "google_session_expired"
        return "google_sign_in_expired"
    if error == "admin_policy_enforced":
        return "google_admin_blocked"
    if error in _CLIENT_REJECTED_ERRORS:
        return "google_client_rejected"
    return None


# Google revokes a grant for every client in the Cloud project, so a disconnect stays local.
GOOGLE_OAUTH_PROTOCOL = OAuthProtocol(
    identity_source="google_userinfo",
    revoke_token="none",  # noqa: S106 - protocol enum, not a credential
    classify_token_error=classify_google_token_error,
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
