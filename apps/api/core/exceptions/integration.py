# apps/api/core/exceptions/integration.py

"""
Custom exceptions that follow our app's error handling patterns for integration operations.

These exceptions provide structured error information for integration operations and integrate with our RFC 7807 problem details format.
"""

from enum import StrEnum
from typing import Any


class IntegrationFailureDisposition(StrEnum):
    """What the application can prove about a failed provider request."""

    NOT_DISPATCHED = "not_dispatched"
    REJECTED = "rejected"
    AMBIGUOUS = "ambiguous"


# Integration Services Errors


class IntegrationError(Exception):
    """
    Base exception for integration service errors.

    Provides context about which provider and operation failed for better
    observability and debugging.
    """

    # Subclasses may set these to override the default 500 response values.
    _status_override: int | None = None
    _title_override: str | None = None
    _type_override: str | None = None

    def __init__(
        self,
        message: str,
        *,
        provider_key: str | None = None,
        connection_id: str | None = None,
        operation: str | None = None,
        original_error: Exception | None = None,
        failure_disposition: IntegrationFailureDisposition | None = None,
        error_code: str | None = None,
    ):
        """
        Initialize integration error with context.

        Args:
            message: Human-readable error message
            provider_key: Provider identifier (e.g., 'google_drive')
            connection_id: Connection UUID
            operation: Operation being performed (e.g., 'list_files', 'upload_file')
            original_error: Original exception that caused this error
            error_code: Stable machine-readable recovery or failure reason
        """
        self.provider_key = provider_key
        self.connection_id = connection_id
        self.operation = operation
        self.original_error = original_error
        self.failure_disposition = failure_disposition
        self.error_code = error_code
        self.user_message = message

        # Build detailed message
        parts = [message]
        if provider_key:
            parts.append(f"provider={provider_key}")
        if connection_id:
            parts.append(f"connection={connection_id}")
        if operation:
            parts.append(f"operation={operation}")

        detailed_message = " | ".join(parts)
        super().__init__(detailed_message)

    def to_problem_details(self) -> dict[str, Any]:
        """Convert to RFC 7807 problem details format"""
        status = self._status_override if self._status_override is not None else 500
        title = self._title_override if self._title_override is not None else "Integration Error"
        type_ = (
            self._type_override
            if self._type_override is not None
            else f"https://httpstatuses.com/{status}"
        )
        problem: dict[str, Any] = {
            "type": type_,
            "title": title,
            "status": status,
            "detail": self.user_message,
        }

        if self.provider_key:
            problem["provider_key"] = self.provider_key

        if self.connection_id:
            problem["connection_id"] = str(self.connection_id)

        if self.operation:
            problem["operation"] = self.operation

        return problem


class IntegrationUnverifiedMutationError(IntegrationError):
    """Report an ambiguous mutation while retaining a validated public result."""

    def __init__(self, message: str, *, result_data: Any | None = None, **kwargs: Any):
        super().__init__(message, **kwargs)
        self.result_data = result_data


class IntegrationConnectionError(IntegrationError):
    """Raised when connection is invalid or not active."""

    _status_override = 400
    _title_override = "Integration Connection Error"


class IntegrationAuthError(IntegrationError):
    """Raised when authentication or token refresh fails."""

    _status_override = 401
    _title_override = "Integration Authentication Error"


class IntegrationCredentialUnavailableError(IntegrationError):
    """Raised when the configured secret store cannot resolve a credential."""

    _status_override = 503
    _title_override = "Integration Credential Unavailable"


class IntegrationRateLimitError(IntegrationError):
    """Raised when rate limit is exceeded."""

    _status_override = 429
    _title_override = "Integration Rate Limit Error"

    def __init__(self, message: str, *, retry_after_seconds: float | None = None, **kwargs: Any):
        super().__init__(message, **kwargs)
        # The provider's Retry-After, when it sent one.
        self.retry_after_seconds = retry_after_seconds


class IntegrationSendingLimitError(IntegrationError):
    """Raised when a mailbox reaches its provider's daily sending limit."""

    _status_override = 429
    _title_override = "Integration Sending Limit Error"


class IntegrationTimeoutError(IntegrationError):
    """Raised when an integration operation times out."""

    _status_override = 504
    _title_override = "Integration Timeout Error"


class IntegrationNotFoundError(IntegrationError):
    """Raised when resource is not found."""

    _status_override = 404
    _title_override = "Integration Resource Not Found"


class IntegrationValidationError(IntegrationError):
    """Raised when input validation fails."""

    _status_override = 400
    _title_override = "Integration Validation Error"


class IntegrationDownloadTooLargeError(IntegrationValidationError):
    """Reports a download exceeding its declared or streamed byte limit."""


class IntegrationReportTooLargeError(IntegrationValidationError):
    """Stops report retrieval when the complete result exceeds its byte limit."""


class IntegrationPermissionError(IntegrationError):
    """Raised when the integration denies access (403)."""

    _status_override = 403
    _title_override = "Integration Permission Error"


class IntegrationToolUnavailableError(IntegrationError):
    """Raised when a provider tool is switched off, such as after a vendor changed it."""

    _status_override = 503
    _title_override = "Integration Tool Unavailable"
