# apps/api/services/integrations/report_results.py

"""Shared retrieval guidance for structured integration reports."""

import json
from dataclasses import dataclass, field
from typing import Any

from pydantic_core import to_jsonable_python

from core.exceptions.integration import IntegrationReportTooLargeError
from services.files.contract import tool_result_max_size_bytes


def report_result_max_bytes() -> int:
    """Use the retained JSON File limit for complete report retrieval."""
    return tool_result_max_size_bytes()


@dataclass
class ReportResultBudget:
    """Bound the combined response pages without discarding report rows."""

    provider_key: str
    operation: str
    maximum: int = field(default_factory=report_result_max_bytes)
    used: int = 0

    @property
    def remaining(self) -> int:
        self._check(self.used + 1)
        return self.maximum - self.used

    def add(self, value: Any, *, extra_bytes: int = 0) -> None:
        size = len(
            json.dumps(
                to_jsonable_python(value), ensure_ascii=False, separators=(",", ":")
            ).encode()
        )
        self._check(self.used + size + extra_bytes)
        self.used += size + extra_bytes

    def _check(self, size: int) -> None:
        if size > self.maximum:
            raise IntegrationReportTooLargeError(
                "The report exceeds the file size limit. No partial report was returned. "
                "Request fewer fields or a shorter date range.",
                provider_key=self.provider_key,
                operation=self.operation,
            )


REPORT_RESULT_GUIDANCE = (
    " For any filtering, ranking, grouping, comparison, or whole-report totals, call this tool "
    "inside run_code so the script receives every row without saving a file, as a dataset to "
    "query in SQL when the report is long. "
    "Call it directly only when you expect a small result you will read in full. "
    "If a direct call returns preview=true, follow its hint to read file_reference rather than "
    "totalling preview rows or repeating the source query."
)
