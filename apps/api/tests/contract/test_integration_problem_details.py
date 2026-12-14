# apps/api/tests/contract/test_integration_problem_details.py

"""Problem-details contracts for integration exceptions."""

from core.exceptions.integration import IntegrationValidationError


def test_integration_problem_detail_is_the_plain_message() -> None:
    problem = IntegrationValidationError(
        "Integration request was rejected",
        provider_key="google_search_console",
        connection_id="connection-1",
        operation="oauth_token_refresh",
    ).to_problem_details()

    assert problem["detail"] == "Integration request was rejected"
    assert problem["provider_key"] == "google_search_console"
    assert problem["operation"] == "oauth_token_refresh"
