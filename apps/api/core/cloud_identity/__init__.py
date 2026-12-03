# apps/api/core/cloud_identity/__init__.py

"""Identity tokens for the cloud identity this process runs as."""

from .gcp_metadata import GcpIdTokenUnavailableError, fetch_gcp_id_token

__all__ = ["GcpIdTokenUnavailableError", "fetch_gcp_id_token"]
