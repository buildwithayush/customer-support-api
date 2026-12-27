import asyncio
import io
from datetime import timedelta
from urllib.parse import urlparse

from fastapi import HTTPException, status
from minio import Minio
from minio.error import S3Error

from customer_support_management_api.core.config import settings
from customer_support_management_api.services.storage.base import StorageProvider


class MinioStorageProvider(StorageProvider):
    """Local/Dev/Test object storage implementation using MinIO S3 API."""

    def __init__(self) -> None:
        # Use the internal endpoint for uploads and deletions over the Docker network.
        self.internal_client = Minio(
            endpoint=settings.STORAGE_ENDPOINT,
            access_key=settings.STORAGE_ACCESS_KEY,
            secret_key=settings.STORAGE_SECRET_KEY,
            secure=settings.STORAGE_SECURE,
            region=settings.STORAGE_REGION,
        )

        # Use the public endpoint so browser presigned URLs have the correct Host header signature.
        parsed_public = urlparse(settings.STORAGE_PUBLIC_URL)
        public_endpoint = parsed_public.netloc or settings.STORAGE_ENDPOINT
        public_secure = parsed_public.scheme == "https"

        self.public_client = Minio(
            endpoint=public_endpoint,
            access_key=settings.STORAGE_ACCESS_KEY,
            secret_key=settings.STORAGE_SECRET_KEY,
            secure=public_secure,
            region=settings.STORAGE_REGION,
        )

    def init_storage(self) -> None:
        """Verify or create the primary and test buckets at startup."""
        for bucket in (settings.STORAGE_BUCKET_NAME, settings.STORAGE_TEST_BUCKET_NAME):
            try:
                if not self.internal_client.bucket_exists(bucket):
                    self.internal_client.make_bucket(bucket)
                    print(f"[Storage:MinIO] Created S3 bucket: {bucket}")
            except S3Error as err:
                print(f"[Storage:MinIO] Bucket initialization error ({bucket}): {err}")
                raise

    def health_check(self) -> bool:
        """Return whether the configured primary bucket is reachable."""
        try:
            return self.internal_client.bucket_exists(settings.STORAGE_BUCKET_NAME)
        except Exception:
            return False

    def _put_object_sync(
        self,
        bucket_name: str,
        object_path: str,
        data_bytes: bytes,
        content_type: str,
    ) -> None:
        try:
            self.internal_client.put_object(
                bucket_name=bucket_name,
                object_name=object_path,
                data=io.BytesIO(data_bytes),
                length=len(data_bytes),
                content_type=content_type,
            )
        except S3Error as err:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to upload image to object storage: {err.code}",
            )

    async def upload_bytes(
        self,
        object_path: str,
        data_bytes: bytes,
        content_type: str = "image/webp",
        bucket_name: str | None = None,
    ) -> None:
        """Upload raw bytes while keeping the blocking SDK call off the event loop."""
        target_bucket = bucket_name or settings.STORAGE_BUCKET_NAME
        await asyncio.to_thread(
            self._put_object_sync,
            target_bucket,
            object_path,
            data_bytes,
            content_type,
        )

    def get_presigned_urls(
        self,
        object_paths: list[str],
        expires_minutes: int = 60,
        bucket_name: str | None = None,
    ) -> list[str]:
        if not object_paths:
            return []

        target_bucket = bucket_name or settings.STORAGE_BUCKET_NAME
        return [
            self.public_client.presigned_get_object(
                bucket_name=target_bucket,
                object_name=path,
                expires=timedelta(minutes=expires_minutes),
            )
            for path in object_paths
        ]

    async def delete_objects(
        self,
        object_paths: list[str],
        bucket_name: str | None = None,
    ) -> None:
        if not object_paths:
            return

        target_bucket = bucket_name or settings.STORAGE_BUCKET_NAME

        def _remove_sync() -> None:
            for path in object_paths:
                try:
                    self.internal_client.remove_object(target_bucket, path)
                except S3Error as err:
                    print(f"[Storage] Warning: Could not delete {path}: {err}")

        await asyncio.to_thread(_remove_sync)
