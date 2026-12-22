# apps/api/services/compute/domain.py

"""Typed compute service inputs, results, and errors."""

from dataclasses import dataclass
from typing import Any

from services.storage.domain import StorageObjectRef
from utils.isolated_service import IsolatedServiceError

# Matches the request cap in apps/compute/compute/__main__.py once encoded as base64.
MAX_INLINE_BYTES = 8 * 1024 * 1024


class ComputeError(IsolatedServiceError):
    """A compute service failure with a stable code.

    The message of a `request` or `rejected` error can quote the file or data.
    """


@dataclass(frozen=True)
class StoredInput:
    """An object the service downloads itself, so its bytes don't pass through the API."""

    ref: StorageObjectRef
    size_bytes: int


@dataclass(frozen=True)
class UploadTarget:
    """Where the service writes an operation's file, and the largest file it may write.

    `ref` must be a new object of this call's own, because a failed call deletes it.
    """

    ref: StorageObjectRef
    content_type: str
    max_size_bytes: int


@dataclass(frozen=True)
class ComputeResult:
    """The worker's result, and the size of the file it wrote, or 0 without one."""

    value: dict[str, Any]
    output_size_bytes: int
