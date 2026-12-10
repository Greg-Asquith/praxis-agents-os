# apps/api/services/storage/providers/s3.py

"""Amazon S3 provider for the storage contract."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections import OrderedDict
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit
from uuid import UUID

from services.storage.domain import (
    SignedDownload,
    SignedUpload,
    StorageBucket,
    StorageObjectRef,
    StoredObject,
    make_storage_object_ref,
)
from services.storage.errors import (
    StorageError,
    StorageNotFoundError,
    StoragePreconditionError,
    StorageProviderUnavailableError,
    StorageValidationError,
)
from services.storage.paths import build_content_disposition, quote_object_key
from services.storage.platform_buckets import platform_bucket_name
from services.storage.provider import STORAGE_STREAM_CHUNK_SIZE
from services.storage.providers._common import (
    as_aware_datetime as _as_aware_datetime,
    require_content_type as _require_content_type,
    require_setting as _require_setting,
    require_staged_import as _require_staged_import,
    spool_chunks,
    string_metadata as _string_metadata,
)
from services.storage.workspace_buckets import s3_workspace_bucket_name, workspace_id_for_ref

if TYPE_CHECKING:
    from core.settings import Settings

S3_BROWSER_CORS_RULE_ID = "PraxisBrowserSignedUploads"
S3_BROWSER_CORS_METHODS = ("GET", "HEAD", "PUT")
S3_BROWSER_CORS_ALLOWED_HEADERS = ("Content-Length", "Content-Type", "If-None-Match")
S3_BROWSER_CORS_EXPOSE_HEADERS = ("Content-Length", "Content-Type", "ETag")
S3_BROWSER_CORS_MAX_AGE_SECONDS = 3600

logger = logging.getLogger(__name__)

try:  # pragma: no cover - exercised through provider-specific extras
    import boto3
except ImportError:  # pragma: no cover - base install intentionally omits SDKs
    boto3 = None

try:  # pragma: no cover - exercised through provider-specific extras
    from botocore.config import Config as BotoConfig
    from botocore.exceptions import ClientError
except ImportError:  # pragma: no cover - base install intentionally omits SDKs
    BotoConfig = None
    ClientError = None


class S3StorageProvider:
    """S3 implementation of the provider-neutral contract."""

    provider_key = "s3"
    signs_direct_uploads = True

    def __init__(
        self,
        *,
        public_bucket_name: str,
        platform_private_bucket: str = "",
        workspace_bucket_prefix: str,
        region_name: str,
        account_id: str,
        public_assets_base_url: str,
        cors_origins: tuple[str, ...] = (),
        public_cache_control: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        client: Any | None = None,
    ) -> None:
        self.public_bucket_name = _require_setting(
            public_bucket_name,
            "S3_PUBLIC_ASSETS_BUCKET",
            provider_key=self.provider_key,
        )
        self.platform_private_bucket = platform_private_bucket
        self.workspace_bucket_prefix = _require_setting(
            workspace_bucket_prefix,
            "WORKSPACE_BUCKET_PREFIX",
            provider_key=self.provider_key,
        )
        self.region_name = _require_setting(
            region_name, "AWS_REGION", provider_key=self.provider_key
        )
        self.account_id = _require_setting(
            account_id, "AWS_ACCOUNT_ID", provider_key=self.provider_key
        )
        self.public_assets_base_url = _require_setting(
            public_assets_base_url,
            "PUBLIC_ASSETS_BASE_URL",
            provider_key=self.provider_key,
        ).rstrip("/")
        self.cors_origins = _normalize_s3_cors_origins(cors_origins)
        self.public_cache_control = public_cache_control
        self.client = (
            client
            if client is not None
            else self._create_client(
                access_key_id=access_key_id,
                secret_access_key=secret_access_key,
            )
        )
        self._ensured_workspace_ids: OrderedDict[UUID, None] = OrderedDict()
        self._ensured_workspace_ids_lock = threading.Lock()
        self._platform_bucket_ensured = False
        self._public_bucket_cors_ensured = False
        self._public_bucket_cors_lock = threading.Lock()

    @classmethod
    def from_settings(cls, settings: Settings) -> S3StorageProvider:
        return cls(
            public_bucket_name=settings.S3_PUBLIC_ASSETS_BUCKET,
            platform_private_bucket=settings.S3_PLATFORM_PRIVATE_BUCKET,
            workspace_bucket_prefix=settings.WORKSPACE_BUCKET_PREFIX,
            region_name=settings.AWS_REGION,
            account_id=settings.AWS_ACCOUNT_ID,
            public_assets_base_url=settings.PUBLIC_ASSETS_BASE_URL or "",
            cors_origins=tuple(settings.cors_origins_list),
            public_cache_control=settings.PUBLIC_ASSETS_CACHE_CONTROL,
            access_key_id=settings.AWS_ACCESS_KEY_ID,
            secret_access_key=settings.AWS_SECRET_ACCESS_KEY.get_secret_value(),
        )

    async def ensure_workspace_bucket(self, workspace_id: UUID) -> None:
        """Create and harden the S3 bucket dedicated to one workspace."""
        with self._ensured_workspace_ids_lock:
            if workspace_id in self._ensured_workspace_ids:
                self._ensured_workspace_ids.move_to_end(workspace_id)
                return
        await self._ensure_private_bucket(
            self._workspace_bucket_name(workspace_id), workspace_id=workspace_id
        )
        with self._ensured_workspace_ids_lock:
            self._ensured_workspace_ids[workspace_id] = None
            if len(self._ensured_workspace_ids) > 256:
                self._ensured_workspace_ids.popitem(last=False)

    async def ensure_platform_bucket(self) -> None:
        """Creates and hardens the configured deployment-private bucket."""
        bucket_name = self._bucket_name(
            make_storage_object_ref(StorageBucket.PLATFORM_PRIVATE, "platform/provisioning")
        )
        if not self._platform_bucket_ensured:
            await self._ensure_private_bucket(bucket_name)
            self._platform_bucket_ensured = True

    async def _ensure_private_bucket(
        self, bucket_name: str, *, workspace_id: UUID | None = None
    ) -> None:
        operation = "ensure_platform_bucket" if workspace_id is None else "ensure_workspace_bucket"
        try:
            await asyncio.to_thread(self.client.head_bucket, Bucket=bucket_name)
        except Exception as exc:
            if not _is_not_found_error(exc):
                raise StorageError(
                    "Failed to inspect private S3 bucket",
                    provider_key=self.provider_key,
                    operation=operation,
                    bucket=bucket_name,
                    original_error=exc,
                ) from exc
            create_params: dict[str, Any] = {
                "Bucket": bucket_name,
                "ObjectOwnership": "BucketOwnerEnforced",
            }
            if workspace_id is not None:
                create_params["BucketNamespace"] = "account-regional"
            if self.region_name != "us-east-1":
                create_params["CreateBucketConfiguration"] = {
                    "LocationConstraint": self.region_name
                }
            try:
                await asyncio.to_thread(self.client.create_bucket, **create_params)
            except Exception as create_exc:
                if not _is_bucket_already_owned_error(create_exc):
                    raise StorageError(
                        "Failed to create private S3 bucket",
                        provider_key=self.provider_key,
                        operation=operation,
                        bucket=bucket_name,
                        original_error=create_exc,
                    ) from create_exc

        try:
            await asyncio.to_thread(
                self.client.put_public_access_block,
                Bucket=bucket_name,
                PublicAccessBlockConfiguration={
                    "BlockPublicAcls": True,
                    "IgnorePublicAcls": True,
                    "BlockPublicPolicy": True,
                    "RestrictPublicBuckets": True,
                },
            )
            await asyncio.to_thread(
                self.client.put_bucket_encryption,
                Bucket=bucket_name,
                ServerSideEncryptionConfiguration={
                    "Rules": [
                        {
                            "ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"},
                            "BucketKeyEnabled": True,
                            "BlockedEncryptionTypes": {"EncryptionType": ["SSE-C"]},
                        }
                    ]
                },
            )
            await asyncio.to_thread(
                self.client.put_bucket_ownership_controls,
                Bucket=bucket_name,
                OwnershipControls={
                    "Rules": [{"ObjectOwnership": "BucketOwnerEnforced"}],
                },
            )
            await asyncio.to_thread(
                self.client.put_bucket_versioning,
                Bucket=bucket_name,
                VersioningConfiguration={"Status": "Enabled"},
            )
            await self._ensure_browser_cors(bucket_name)
            await self._ensure_https_only_policy(bucket_name)
            try:
                tag_response = await asyncio.to_thread(
                    self.client.get_bucket_tagging,
                    Bucket=bucket_name,
                )
            except Exception as tag_exc:
                if not _is_no_such_tag_set_error(tag_exc):
                    raise
                existing_tags = []
            else:
                existing_tags = tag_response.get("TagSet", [])
            tags_by_key = {
                str(tag["Key"]): {"Key": str(tag["Key"]), "Value": str(tag["Value"])}
                for tag in existing_tags
            }
            tag_key = "praxis-platform" if workspace_id is None else "praxis-workspace"
            tag = {"Key": tag_key, "Value": "true" if workspace_id is None else str(workspace_id)}
            if tags_by_key.get(tag_key) != tag:
                tags_by_key[tag_key] = tag
                await asyncio.to_thread(
                    self.client.put_bucket_tagging,
                    Bucket=bucket_name,
                    Tagging={"TagSet": list(tags_by_key.values())},
                )
        except Exception as exc:
            raise StorageError(
                "Failed to harden private S3 bucket",
                provider_key=self.provider_key,
                operation=operation,
                bucket=bucket_name,
                original_error=exc,
            ) from exc

    async def put_object(
        self,
        ref: StorageObjectRef,
        data: bytes,
        *,
        content_type: str | None = None,
        cache_control: str | None = None,
        metadata: dict[str, str] | None = None,
        overwrite: bool = True,
    ) -> StoredObject:
        await self._ensure_bucket_for(ref)
        resolved_cache_control = cache_control
        if ref.bucket == StorageBucket.PUBLIC and resolved_cache_control is None:
            resolved_cache_control = self.public_cache_control

        params: dict[str, Any] = {
            "Bucket": self._bucket_name(ref),
            "Key": ref.key,
            "Body": data,
        }
        if content_type:
            params["ContentType"] = content_type
        if resolved_cache_control:
            params["CacheControl"] = resolved_cache_control
        if metadata:
            params["Metadata"] = _string_metadata(metadata)
        if not overwrite:
            params["IfNoneMatch"] = "*"
        return await self._put(ref, params)

    async def put_object_stream(
        self,
        ref: StorageObjectRef,
        chunks: AsyncIterator[bytes],
        *,
        content_type: str,
    ) -> StoredObject:
        await self._ensure_bucket_for(ref)
        with await spool_chunks(chunks) as spooled:
            return await self._put(
                ref,
                {
                    "Bucket": self._bucket_name(ref),
                    "Key": ref.key,
                    "Body": spooled,
                    "ContentType": content_type,
                    "IfNoneMatch": "*",
                },
            )

    async def _ensure_bucket_for(self, ref: StorageObjectRef) -> None:
        workspace_id = workspace_id_for_ref(ref)
        if ref.bucket == StorageBucket.PLATFORM_PRIVATE:
            self._bucket_name(ref)
            await self.ensure_platform_bucket()
        elif workspace_id is not None:
            await self.ensure_workspace_bucket(workspace_id)

    async def _put(self, ref: StorageObjectRef, params: dict[str, Any]) -> StoredObject:
        try:
            await asyncio.to_thread(self.client.put_object, **params)
        except Exception as exc:
            if _is_precondition_error(exc):
                raise StoragePreconditionError(
                    "Storage object already exists",
                    provider_key=self.provider_key,
                    operation="put_object",
                    bucket=ref.bucket.value,
                    object_key=ref.key,
                    original_error=exc,
                ) from exc
            raise StorageError(
                "Failed to upload S3 object",
                provider_key=self.provider_key,
                operation="put_object",
                bucket=ref.bucket.value,
                object_key=ref.key,
                original_error=exc,
            ) from exc

        stored = await self.stat_object(ref)
        if stored is None:
            raise StorageNotFoundError(
                "Stored object could not be read after write",
                provider_key=self.provider_key,
                operation="put_object",
                bucket=ref.bucket.value,
                object_key=ref.key,
            )
        return stored

    async def get_object(self, ref: StorageObjectRef) -> bytes:
        bucket_name = self._bucket_name(ref)
        try:
            response = await asyncio.to_thread(
                self.client.get_object,
                Bucket=bucket_name,
                Key=ref.key,
            )
            body = response["Body"]
            try:
                return await asyncio.to_thread(body.read)
            finally:
                close = getattr(body, "close", None)
                if callable(close):
                    close()
        except Exception as exc:
            if _is_not_found_error(exc):
                raise StorageNotFoundError(
                    "Storage object not found",
                    provider_key=self.provider_key,
                    operation="get_object",
                    bucket=ref.bucket.value,
                    object_key=ref.key,
                ) from exc
            raise StorageError(
                "Failed to download S3 object",
                provider_key=self.provider_key,
                operation="get_object",
                bucket=ref.bucket.value,
                object_key=ref.key,
                original_error=exc,
            ) from exc

    async def stream_object(self, ref: StorageObjectRef):
        bucket_name = self._bucket_name(ref)
        try:
            response = await asyncio.to_thread(
                self.client.get_object,
                Bucket=bucket_name,
                Key=ref.key,
            )
            body = response["Body"]
        except Exception as exc:
            if _is_not_found_error(exc):
                raise StorageNotFoundError(
                    "Storage object not found",
                    provider_key=self.provider_key,
                    operation="stream_object",
                    bucket=ref.bucket.value,
                    object_key=ref.key,
                ) from exc
            raise StorageError(
                "Failed to stream S3 object",
                provider_key=self.provider_key,
                operation="stream_object",
                bucket=ref.bucket.value,
                object_key=ref.key,
                original_error=exc,
            ) from exc

        try:
            iter_chunks = getattr(body, "iter_chunks", None)
            if callable(iter_chunks):
                iterator = iter_chunks(chunk_size=STORAGE_STREAM_CHUNK_SIZE)
                while True:
                    chunk = await asyncio.to_thread(_next_or_none, iterator)
                    if chunk is None:
                        break
                    if chunk:
                        yield chunk
                return

            while True:
                chunk = await asyncio.to_thread(body.read, STORAGE_STREAM_CHUNK_SIZE)
                if not chunk:
                    break
                yield chunk
        except Exception as exc:
            raise StorageError(
                "Failed to stream S3 object",
                provider_key=self.provider_key,
                operation="stream_object",
                bucket=ref.bucket.value,
                object_key=ref.key,
                original_error=exc,
            ) from exc
        finally:
            close = getattr(body, "close", None)
            if callable(close):
                close()

    async def stat_object(self, ref: StorageObjectRef) -> StoredObject | None:
        bucket_name = self._bucket_name(ref)
        try:
            response = await asyncio.to_thread(
                self.client.head_object,
                Bucket=bucket_name,
                Key=ref.key,
            )
        except Exception as exc:
            if _is_not_found_error(exc):
                return None
            raise StorageError(
                "Failed to read S3 object metadata",
                provider_key=self.provider_key,
                operation="stat_object",
                bucket=ref.bucket.value,
                object_key=ref.key,
                original_error=exc,
            ) from exc

        etag = str(response.get("ETag") or "").strip('"')
        return StoredObject(
            ref=ref,
            size_bytes=int(response.get("ContentLength") or 0),
            etag=etag,
            content_type=response.get("ContentType"),
            cache_control=response.get("CacheControl"),
            metadata=_string_metadata(response.get("Metadata")),
            public_url=self.public_url(ref),
            updated_at=_as_aware_datetime(response.get("LastModified")),
        )

    async def delete_object(self, ref: StorageObjectRef) -> bool:
        if await self.stat_object(ref) is None:
            return False
        try:
            await asyncio.to_thread(
                self.client.delete_object,
                Bucket=self._bucket_name(ref),
                Key=ref.key,
            )
            return True
        except Exception as exc:
            raise StorageError(
                "Failed to delete S3 object",
                provider_key=self.provider_key,
                operation="delete_object",
                bucket=ref.bucket.value,
                object_key=ref.key,
                original_error=exc,
            ) from exc

    async def promote_object(
        self,
        source: StorageObjectRef,
        destination: StorageObjectRef,
        *,
        expected_source_etag: str,
    ) -> StoredObject:
        if source.bucket != destination.bucket or source == destination:
            raise StorageValidationError(
                "Storage promotion requires distinct objects in the same bucket",
                provider_key=self.provider_key,
                operation="promote_object",
                bucket=destination.bucket.value,
                object_key=destination.key,
            )

        source_workspace_id = workspace_id_for_ref(source)
        destination_workspace_id = workspace_id_for_ref(destination)
        if source_workspace_id != destination_workspace_id:
            raise StorageValidationError(
                "Storage promotion cannot cross workspace buckets",
                provider_key=self.provider_key,
                operation="promote_object",
                bucket=destination.bucket.value,
                object_key=destination.key,
            )
        await self._ensure_bucket_for(destination)
        return await self._copy_pinned(
            source, destination, expected_source_etag, operation="promote_object"
        )

    async def import_staged_object(
        self,
        source: StorageObjectRef,
        destination: StorageObjectRef,
        *,
        expected_source_etag: str,
    ) -> StoredObject:
        workspace_id = _require_staged_import(source, destination, provider_key=self.provider_key)
        await self.ensure_workspace_bucket(workspace_id)
        return await self._copy_pinned(
            source, destination, expected_source_etag, operation="import_staged_object"
        )

    async def _copy_pinned(
        self,
        source: StorageObjectRef,
        destination: StorageObjectRef,
        expected_source_etag: str,
        *,
        operation: str,
    ) -> StoredObject:
        """Copies the source only while its ETag matches, into a new destination object."""
        try:
            await asyncio.to_thread(
                self.client.copy_object,
                Bucket=self._bucket_name(destination),
                Key=destination.key,
                CopySource={"Bucket": self._bucket_name(source), "Key": source.key},
                CopySourceIfMatch=f'"{expected_source_etag}"',
                IfNoneMatch="*",
                MetadataDirective="COPY",
            )
        except Exception as exc:
            if _is_precondition_error(exc):
                raise StoragePreconditionError(
                    "Storage copy precondition failed",
                    provider_key=self.provider_key,
                    operation=operation,
                    bucket=destination.bucket.value,
                    object_key=destination.key,
                    original_error=exc,
                ) from exc
            if _is_not_found_error(exc):
                raise StorageNotFoundError(
                    "Storage copy source was not found",
                    provider_key=self.provider_key,
                    operation=operation,
                    bucket=source.bucket.value,
                    object_key=source.key,
                    original_error=exc,
                ) from exc
            raise StorageError(
                "Failed to copy S3 object",
                provider_key=self.provider_key,
                operation=operation,
                bucket=destination.bucket.value,
                object_key=destination.key,
                original_error=exc,
            ) from exc

        stored = await self.stat_object(destination)
        if stored is None:
            raise StorageNotFoundError(
                "Copied object could not be read after copy",
                provider_key=self.provider_key,
                operation=operation,
                bucket=destination.bucket.value,
                object_key=destination.key,
            )
        return stored

    async def create_signed_upload(
        self,
        ref: StorageObjectRef,
        *,
        content_type: str,
        expected_size_bytes: int,
        expires_in: timedelta,
    ) -> SignedUpload:
        workspace_id = workspace_id_for_ref(ref)
        if ref.bucket == StorageBucket.PLATFORM_PRIVATE:
            self._bucket_name(ref)
            await self.ensure_platform_bucket()
        elif workspace_id is not None:
            await self.ensure_workspace_bucket(workspace_id)
        elif ref.bucket == StorageBucket.PUBLIC:
            await self._ensure_public_bucket_cors()
        normalized_content_type = _require_content_type(
            content_type, provider_key=self.provider_key, ref=ref
        )
        bucket_name = self._bucket_name(ref)
        expires_at = datetime.now(UTC) + expires_in
        try:
            url = await asyncio.to_thread(
                self.client.generate_presigned_url,
                "put_object",
                Params={
                    "Bucket": bucket_name,
                    "Key": ref.key,
                    "ContentType": normalized_content_type,
                    "ContentLength": expected_size_bytes,
                    "IfNoneMatch": "*",
                },
                ExpiresIn=max(1, int(expires_in.total_seconds())),
                HttpMethod="PUT",
            )
        except Exception as exc:
            logger.exception(
                "S3 signed upload URL generation failed",
                extra={"error_type": type(exc).__name__},
            )
            raise StorageError(
                "Failed to create S3 signed upload URL",
                provider_key=self.provider_key,
                operation="create_signed_upload",
                bucket=ref.bucket.value,
                object_key=ref.key,
                original_error=exc,
            ) from exc
        return SignedUpload(
            ref=ref,
            url=str(url),
            headers={"content-type": normalized_content_type, "if-none-match": "*"},
            expires_at=expires_at,
        )

    async def create_signed_staging_upload(
        self,
        ref: StorageObjectRef,
        *,
        content_type: str,
        max_size_bytes: int,
        expires_in: timedelta,
    ) -> SignedUpload:
        raise StorageProviderUnavailableError(
            "S3 has no renderer staging uploads yet",
            provider_key=self.provider_key,
            operation="create_signed_staging_upload",
        )

    async def create_signed_download(
        self,
        ref: StorageObjectRef,
        *,
        expires_in: timedelta,
        force_download: bool = False,
        filename: str | None = None,
    ) -> SignedDownload:
        expires_at = datetime.now(UTC) + expires_in
        if ref.bucket == StorageBucket.PUBLIC:
            return SignedDownload(ref=ref, url=self.public_url(ref) or "", expires_at=expires_at)

        params = {"Bucket": self._bucket_name(ref), "Key": ref.key}
        response_disposition = (
            build_content_disposition(filename or ref.key.rsplit("/", 1)[-1])
            if force_download
            else None
        )
        if response_disposition:
            params["ResponseContentDisposition"] = response_disposition

        try:
            url = await asyncio.to_thread(
                self.client.generate_presigned_url,
                "get_object",
                Params=params,
                ExpiresIn=max(1, int(expires_in.total_seconds())),
                HttpMethod="GET",
            )
        except Exception as exc:
            logger.exception(
                "S3 signed download URL generation failed",
                extra={"error_type": type(exc).__name__},
            )
            raise StorageError(
                "Failed to create S3 signed download URL",
                provider_key=self.provider_key,
                operation="create_signed_download",
                bucket=ref.bucket.value,
                object_key=ref.key,
                original_error=exc,
            ) from exc
        headers = {}
        if response_disposition:
            headers["content-disposition"] = response_disposition
        return SignedDownload(ref=ref, url=str(url), headers=headers, expires_at=expires_at)

    def public_url(self, ref: StorageObjectRef) -> str | None:
        if ref.bucket != StorageBucket.PUBLIC:
            return None
        return f"{self.public_assets_base_url}/{quote_object_key(ref.key)}"

    def model_input_uri(self, ref: StorageObjectRef) -> str | None:
        return None

    def require_valid_upload_signature(
        self,
        ref: StorageObjectRef,
        *,
        expires: int,
        signature: str,
        content_type: str,
        expected_size_bytes: int,
        bounded: bool = False,
    ) -> None:
        self._raise_no_local_signature("require_valid_upload_signature")

    def require_valid_download_signature(
        self,
        ref: StorageObjectRef,
        *,
        expires: int,
        signature: str,
        force_download: bool = False,
        filename: str = "",
    ) -> None:
        self._raise_no_local_signature("require_valid_download_signature")

    def _bucket_name(self, ref: StorageObjectRef) -> str:
        if ref.bucket == StorageBucket.PLATFORM_PRIVATE:
            return platform_bucket_name(
                ref,
                self.platform_private_bucket,
                workspace_bucket_prefix=self.workspace_bucket_prefix,
                setting_name="S3_PLATFORM_PRIVATE_BUCKET",
                provider_key=self.provider_key,
                public_bucket_name=self.public_bucket_name,
            )
        workspace_id = workspace_id_for_ref(ref)
        if workspace_id is None:
            return self.public_bucket_name
        return self._workspace_bucket_name(workspace_id)

    def _workspace_bucket_name(self, workspace_id: UUID) -> str:
        return s3_workspace_bucket_name(
            self.workspace_bucket_prefix,
            workspace_id,
            account_id=self.account_id,
            region=self.region_name,
        )

    async def _ensure_https_only_policy(self, bucket_name: str) -> None:
        try:
            response = await asyncio.to_thread(
                self.client.get_bucket_policy,
                Bucket=bucket_name,
            )
        except Exception as exc:
            if not _is_no_such_bucket_policy_error(exc):
                raise
            policy: dict[str, Any] = {"Version": "2012-10-17", "Statement": []}
        else:
            policy = json.loads(response["Policy"])

        statements = policy.get("Statement")
        if isinstance(statements, dict):
            statements = [statements]
        elif not isinstance(statements, list):
            raise StorageValidationError(
                "Private S3 bucket policy must contain a Statement list",
                provider_key=self.provider_key,
                operation="ensure_https_only_policy",
                bucket=bucket_name,
            )
        https_only_statement = {
            "Sid": "DenyInsecureTransport",
            "Effect": "Deny",
            "Principal": "*",
            "Action": "s3:*",
            "Resource": [f"arn:aws:s3:::{bucket_name}", f"arn:aws:s3:::{bucket_name}/*"],
            "Condition": {"Bool": {"aws:SecureTransport": "false"}},
        }
        if https_only_statement in statements:
            return
        policy["Statement"] = [
            statement
            for statement in statements
            if not isinstance(statement, dict) or statement.get("Sid") != "DenyInsecureTransport"
        ] + [https_only_statement]
        await asyncio.to_thread(
            self.client.put_bucket_policy,
            Bucket=bucket_name,
            Policy=json.dumps(policy, separators=(",", ":"), sort_keys=True),
        )

    async def _ensure_public_bucket_cors(self) -> None:
        with self._public_bucket_cors_lock:
            if self._public_bucket_cors_ensured:
                return
        await self._ensure_browser_cors(self.public_bucket_name)
        with self._public_bucket_cors_lock:
            self._public_bucket_cors_ensured = True

    async def _ensure_browser_cors(self, bucket_name: str) -> None:
        if not self.cors_origins:
            raise StorageProviderUnavailableError(
                "S3 browser uploads require explicit ALLOWED_CORS_ORIGINS",
                provider_key=self.provider_key,
                operation="configure_bucket_cors",
                bucket=bucket_name,
            )
        try:
            try:
                response = await asyncio.to_thread(
                    self.client.get_bucket_cors,
                    Bucket=bucket_name,
                )
            except Exception as exc:
                if not _is_no_such_cors_configuration_error(exc):
                    raise
                existing_rules = []
            else:
                existing_rules = response.get("CORSRules", [])
            browser_rule = _s3_browser_cors_rule(self.cors_origins)
            if browser_rule in existing_rules:
                return
            rules = [
                rule
                for rule in existing_rules
                if not isinstance(rule, dict) or rule.get("ID") != S3_BROWSER_CORS_RULE_ID
            ]
            rules.append(browser_rule)
            await asyncio.to_thread(
                self.client.put_bucket_cors,
                Bucket=bucket_name,
                CORSConfiguration={"CORSRules": rules},
            )
        except Exception as exc:
            logger.exception(
                "S3 browser upload CORS convergence failed",
                extra={"error_type": type(exc).__name__},
            )
            raise StorageError(
                "Failed to configure S3 browser upload CORS",
                provider_key=self.provider_key,
                operation="configure_bucket_cors",
                bucket=bucket_name,
                original_error=exc,
            ) from exc

    def _create_client(self, *, access_key_id: str | None, secret_access_key: str | None):
        if boto3 is None or BotoConfig is None:
            raise StorageProviderUnavailableError(
                "S3 storage requires the boto3 extra",
                provider_key=self.provider_key,
                operation="create_client",
            )
        has_access_key = bool((access_key_id or "").strip())
        has_secret_key = bool((secret_access_key or "").strip())
        if has_access_key != has_secret_key:
            raise StorageProviderUnavailableError(
                "AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY must be configured together",
                provider_key=self.provider_key,
                operation="create_client",
            )

        kwargs: dict[str, Any] = {
            "region_name": self.region_name,
            "config": BotoConfig(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
            ),
        }
        if has_access_key and has_secret_key:
            kwargs["aws_access_key_id"] = access_key_id
            kwargs["aws_secret_access_key"] = secret_access_key
        try:
            return boto3.client("s3", **kwargs)
        except Exception as exc:
            raise StorageProviderUnavailableError(
                "Failed to initialize S3 storage client",
                provider_key=self.provider_key,
                operation="create_client",
                original_error=exc,
            ) from exc

    def _raise_no_local_signature(self, operation: str) -> None:
        raise StorageProviderUnavailableError(
            "S3 signed URLs are verified by S3, not local callback routes",
            provider_key=self.provider_key,
            operation=operation,
        )


def _is_not_found_error(exc: Exception) -> bool:
    if ClientError is not None and isinstance(exc, ClientError):
        code = exc.response.get("Error", {}).get("Code")
        return str(code) in {"404", "NoSuchKey", "NoSuchBucket", "NotFound"}
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        code = response.get("Error", {}).get("Code")
        return str(code) in {"404", "NoSuchKey", "NoSuchBucket", "NotFound"}
    return getattr(exc, "status_code", None) == 404


def _is_precondition_error(exc: Exception) -> bool:
    response = getattr(exc, "response", None)
    if not isinstance(response, dict):
        return getattr(exc, "status_code", None) in {409, 412}
    code = str(response.get("Error", {}).get("Code", ""))
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return code in {
        "409",
        "412",
        "ConditionalRequestConflict",
        "PreconditionFailed",
    } or status in {409, 412}


def _is_bucket_already_owned_error(exc: Exception) -> bool:
    response = getattr(exc, "response", None)
    if not isinstance(response, dict):
        return False
    return str(response.get("Error", {}).get("Code", "")) == "BucketAlreadyOwnedByYou"


def _is_no_such_tag_set_error(exc: Exception) -> bool:
    response = getattr(exc, "response", None)
    if not isinstance(response, dict):
        return False
    return str(response.get("Error", {}).get("Code", "")) == "NoSuchTagSet"


def _is_no_such_bucket_policy_error(exc: Exception) -> bool:
    response = getattr(exc, "response", None)
    if not isinstance(response, dict):
        return False
    return str(response.get("Error", {}).get("Code", "")) == "NoSuchBucketPolicy"


def _is_no_such_cors_configuration_error(exc: Exception) -> bool:
    response = getattr(exc, "response", None)
    if not isinstance(response, dict):
        return False
    return str(response.get("Error", {}).get("Code", "")) == "NoSuchCORSConfiguration"


def _normalize_s3_cors_origins(origins: tuple[str, ...]) -> tuple[str, ...]:
    normalized: list[str] = []
    for origin in origins:
        parsed = urlsplit(origin.strip())
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or "*" in (parsed.hostname or "")
        ):
            raise StorageProviderUnavailableError(
                "S3 browser CORS origins must be explicit HTTP(S) origins",
                provider_key="s3",
                operation="configure_bucket_cors",
            )
        normalized.append(f"{parsed.scheme}://{parsed.netloc}")
    return tuple(dict.fromkeys(normalized))


def _s3_browser_cors_rule(origins: tuple[str, ...]) -> dict[str, object]:
    return {
        "ID": S3_BROWSER_CORS_RULE_ID,
        "AllowedOrigins": list(origins),
        "AllowedMethods": list(S3_BROWSER_CORS_METHODS),
        "AllowedHeaders": list(S3_BROWSER_CORS_ALLOWED_HEADERS),
        "ExposeHeaders": list(S3_BROWSER_CORS_EXPOSE_HEADERS),
        "MaxAgeSeconds": S3_BROWSER_CORS_MAX_AGE_SECONDS,
    }


def _next_or_none(iterator):
    return next(iterator, None)
