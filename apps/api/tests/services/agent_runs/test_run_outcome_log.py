# apps/api/tests/services/agent_runs/test_run_outcome_log.py

import logging
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from services.agent_runs.run_outcome_log import exception_log_fields, log_run_outcome


@pytest.mark.parametrize(
    ("error_code", "level"),
    [("approval_expired", logging.WARNING), ("agent_run_failed", logging.ERROR)],
)
def test_only_unexpected_failures_log_as_errors(caplog, error_code, level):
    run = SimpleNamespace(
        id=uuid4(),
        conversation_id=uuid4(),
        parent_run_id=None,
        workspace_id=uuid4(),
        status="failed",
        error_code=error_code,
        outcome=None,
        started_at=None,
        created_at=datetime.now(UTC),
    )
    with caplog.at_level(logging.INFO):
        log_run_outcome(run)
    [record] = caplog.records
    assert record.levelno == level


def test_a_wrapped_failure_keeps_its_root_cause_location():
    def read_file():
        raise ValueError

    try:
        try:
            read_file()
        except ValueError as exc:
            raise RuntimeError from exc
    except RuntimeError as exc:
        fields = exception_log_fields(exc)

    assert fields["exception_cause_type"] == "ValueError"
    assert "read_file" in fields["exception_frames"]
