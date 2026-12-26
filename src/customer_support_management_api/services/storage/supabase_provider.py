import httpx
from fastapi import HTTPException, status

from customer_support_management_api.core.config import settings
from customer_support_management_api.services.storage.base import StorageProvider


class SupabaseStorageProvider(StorageProvider):
    """Production object storage implementation using Supabase Storage REST API."""

    def __init__(self) -> None:
        if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_ROLE_KEY:
            raise ValueError(
                "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set "
                "when STORAGE_PROVIDER='supabase'."
            )

        self.base_url = settings.SUPABASE_URL.rstrip("/")
        self.default_bucket = settings.SUPABASE_STORAGE_BUCKET
        self.headers = {
            "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
            "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
        }

    def init_storage(self) -> None:
        """Report the configured bucket. Supabase buckets are managed separately."""
        print(f"[Storage:Supabase] Using bucket: {self.default_bucket}")

    def health_check(self) -> bool:
        """Check whether the configured Supabase bucket is reachable."""
        try:
            with httpx.Client(timeout=5.0) as client:
                res = client.get(
                    f"{self.base_url}/storage/v1/bucket/{self.default_bucket}",
                    headers=self.headers,
                )
            return res.status_code == 200
        except Exception:
            return False

    async def upload_bytes(
        self,
        object_path: str,
        data_bytes: bytes,
        content_type: str = "image/webp",
        bucket_name: str | None = None,
    ) -> None:
        """Upload raw bytes through the Supabase Storage REST API."""
        target_bucket = bucket_name or self.default_bucket
        url = f"{self.base_url}/storage/v1/object/{target_bucket}/{object_path}"
        upload_headers = {
            **self.headers,
            "Content-Type": content_type,
            "x-upsert": "true",
        }

        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.post(url, content=data_bytes, headers=upload_headers)

        if res.status_code not in (200, 201):
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to upload image to Supabase Storage: {res.status_code}",
            )

    def get_presigned_urls(
        self,
        object_paths: list[str],
        expires_minutes: int = 60,
        bucket_name: str | None = None,
    ) -> list[str]:
        """Generate temporary browser-accessible signed URLs."""
        if not object_paths:
            return []

        target_bucket = bucket_name or self.default_bucket
        expires_in_seconds = expires_minutes * 60
        url = f"{self.base_url}/storage/v1/object/sign/{target_bucket}"

        with httpx.Client(timeout=10.0) as client:
            res = client.post(
                url,
                json={"expiresIn": expires_in_seconds, "paths": object_paths},
                headers=self.headers,
            )

        if res.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to generate signed URLs from Supabase: {res.status_code}",
            )

        # Supabase returns entries such as
        # {"signedURL": "/object/sign/bucket/path?token=..."}.
        signed_items = res.json()
        urls: list[str] = []
        for item in signed_items:
            signed_url = item.get("signedURL")
            if not signed_url:
                continue
            if signed_url.startswith(("http://", "https://")):
                urls.append(signed_url)
            else:
                urls.append(f"{self.base_url}/storage/v1{signed_url}")
        return urls

    async def delete_objects(
        self,
        object_paths: list[str],
        bucket_name: str | None = None,
    ) -> None:
        """Safely remove objects through the Supabase Storage REST API."""
        if not object_paths:
            return

        target_bucket = bucket_name or self.default_bucket
        url = f"{self.base_url}/storage/v1/object/{target_bucket}"

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.request(
                    "DELETE",
                    url,
                    json={"prefixes": object_paths},
                    headers=self.headers,
                )
        except Exception as err:
            print(f"[Storage:Supabase] Warning: Could not delete objects: {err}")
