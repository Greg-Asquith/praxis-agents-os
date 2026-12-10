# apps/api/services/integrations/credentials/__init__.py

"""Credential operations.

Webhook MAC secrets use the same reference service, with names shaped as
``integrations/{provider_key}/{connection_id}/webhook/{webhook_id}``.
"""

from services.integrations.credentials.build_personal_oauth_access_token_resolver import (
    build_personal_oauth_access_token_resolver,
)
from services.integrations.credentials.ensure_fresh_credential import (
    ensure_fresh_credential,
)
from services.integrations.credentials.find_duplicate_principals import (
    find_duplicate_principals,
)
from services.integrations.credentials.get_usable_connection_credential import (
    get_usable_connection_credential,
)
from services.integrations.credentials.google_service_account import (
    GoogleServiceAccountTokenProvider,
    parse_google_service_account_json,
)
from services.integrations.credentials.resolve_personal_password import (
    PersonalPassword,
    resolve_personal_password,
)
from services.integrations.credentials.revoke_credential import revoke_credential
from services.integrations.credentials.store_oauth_credential import store_oauth_credential
from services.integrations.credentials.store_secret_reference_credential import (
    store_secret_reference_credential,
)

__all__ = [
    "GoogleServiceAccountTokenProvider",
    "PersonalPassword",
    "build_personal_oauth_access_token_resolver",
    "ensure_fresh_credential",
    "find_duplicate_principals",
    "get_usable_connection_credential",
    "parse_google_service_account_json",
    "resolve_personal_password",
    "revoke_credential",
    "store_oauth_credential",
    "store_secret_reference_credential",
]
