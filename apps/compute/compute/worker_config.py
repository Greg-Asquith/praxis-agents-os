# apps/compute/compute/worker_config.py

"""Limits the worker code runs under, set by the deployment and never by a request."""

import os
from dataclasses import asdict, dataclass
from typing import Any

MIB = 1024 * 1024


@dataclass(frozen=True)
class PackageLimits:
    """The Office package limits, with the field names the worker code expects."""

    max_entries: int = 5_000
    max_uncompressed_bytes: int = 200 * MIB
    max_compression_ratio: int = 100


@dataclass(frozen=True)
class WorkerConfig:
    """The worker limits. Names and defaults match the API's settings.

    A dataset child gets the service's whole child memory limit, and a document
    child gets the smaller `document_memory_bytes`.
    """

    document_memory_bytes: int = 768 * MIB
    dataset_memory_max_mb: int = 256
    dataset_threads: int = 2
    package_limits: PackageLimits = PackageLimits()

    @classmethod
    def from_environment(cls) -> "WorkerConfig":
        """Reads the limits, refusing to start with one that isn't a positive whole number."""
        return cls(
            document_memory_bytes=_limit(
                "DOCUMENT_TOOLS_WORKER_MEMORY_BYTES", cls.document_memory_bytes
            ),
            dataset_memory_max_mb=_limit("AGENT_DATASET_MEMORY_MAX_MB", cls.dataset_memory_max_mb),
            dataset_threads=_limit("AGENT_DATASET_THREADS", cls.dataset_threads),
            package_limits=PackageLimits(
                max_entries=_limit("DOCUMENT_TOOLS_MAX_ZIP_ENTRIES", PackageLimits.max_entries),
                max_uncompressed_bytes=_limit(
                    "DOCUMENT_TOOLS_MAX_UNCOMPRESSED_BYTES", PackageLimits.max_uncompressed_bytes
                ),
                max_compression_ratio=_limit(
                    "DOCUMENT_TOOLS_MAX_COMPRESSION_RATIO", PackageLimits.max_compression_ratio
                ),
            ),
        )

    def for_child(self) -> dict[str, Any]:
        """Returns the configuration keys the worker code reads."""
        return {
            "memory_max_mb": self.dataset_memory_max_mb,
            "threads": self.dataset_threads,
            "limits": asdict(self.package_limits),
        }


def _limit(name: str, default: int) -> int:
    value = os.environ.get(name, str(default))
    if not value.isdecimal() or int(value) < 1:
        raise SystemExit(f"{name} must be a whole number above zero")
    return int(value)
