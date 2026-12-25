from abc import ABC, abstractmethod


class StorageProvider(ABC):
    """Contract for all object storage providers (MinIO, Supabase, etc.)."""

    @abstractmethod
    def init_storage(self) -> None:
        """Startup hook: verify/create required buckets if applicable."""

    @abstractmethod
    def health_check(self) -> bool:
        """Return True if the storage backend is reachable."""

    @abstractmethod
    async def upload_bytes(
        self,
        object_path: str,
        data_bytes: bytes,
        content_type: str = "image/webp",
        bucket_name: str | None = None,
    ) -> None:
        """Upload raw bytes to the given object path."""

    @abstractmethod
    def get_presigned_urls(
        self,
        object_paths: list[str],
        expires_minutes: int = 60,
        bucket_name: str | None = None,
    ) -> list[str]:
        """Generate temporary browser-accessible signed URLs."""

    @abstractmethod
    async def delete_objects(
        self,
        object_paths: list[str],
        bucket_name: str | None = None,
    ) -> None:
        """Safely delete one or more objects from storage."""