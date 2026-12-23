# apps/api/services/compute/utils.py

"""Access checks for the objects a compute operation reads and writes."""

from collections.abc import Sequence
from uuid import UUID

from services.compute.domain import ComputeError, StoredInput, UploadTarget
from services.media.domain import MEDIA_STAGING_PREFIX
from services.storage.domain import StorageBucket, StorageObjectRef
from services.storage.workspace_buckets import workspace_id_for_ref


def require_workspace_objects(
    workspace_id: UUID | None,
    inputs: Sequence[bytes | StoredInput],
    output: UploadTarget | None = None,
) -> None:
    """Refuses to read another workspace's object, or to write outside this workspace.

    Raises:
        ComputeError: With the code `forbidden`, if an object isn't allowed.
    """
    readable = all(
        _is_readable(item.ref, workspace_id) for item in inputs if isinstance(item, StoredInput)
    )
    writable = (
        output is None
        or _is_owned(output.ref, workspace_id)
        or _is_staged_for(output.ref, workspace_id)
    )
    if not readable or not writable:
        raise ComputeError("forbidden", "The file isn't in this workspace.")


def _is_readable(ref: StorageObjectRef, workspace_id: UUID | None) -> bool:
    if ref.bucket != StorageBucket.PLATFORM_PRIVATE:
        return _is_owned(ref, workspace_id)
    # Staging holds each workspace's own bytes; other platform objects are shared.
    return not ref.key.startswith(f"{MEDIA_STAGING_PREFIX}/") or _is_staged_for(ref, workspace_id)


def _is_owned(ref: StorageObjectRef, workspace_id: UUID | None) -> bool:
    return (
        workspace_id is not None
        and ref.bucket == StorageBucket.PRIVATE
        and workspace_id_for_ref(ref) == workspace_id
    )


def _is_staged_for(ref: StorageObjectRef, workspace_id: UUID | None) -> bool:
    return (
        workspace_id is not None
        and ref.bucket == StorageBucket.PLATFORM_PRIVATE
        and ref.key.startswith(f"{MEDIA_STAGING_PREFIX}/{workspace_id}/")
    )
