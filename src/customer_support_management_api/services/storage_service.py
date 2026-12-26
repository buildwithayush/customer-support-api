import asyncio
import io
import uuid

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError

from customer_support_management_api.core.config import settings
from customer_support_management_api.services.storage.base import StorageProvider
from customer_support_management_api.services.storage.minio_provider import (
    MinioStorageProvider,
)

ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB per image.
MAX_IMAGES_PER_UPLOAD = 2
MAX_IMAGE_DIMENSION = 1600
WEBP_QUALITY = 82


def _build_storage_provider() -> StorageProvider:
    """Create the configured storage provider."""
    provider = settings.STORAGE_PROVIDER.strip().lower()

    if provider == "minio":
        return MinioStorageProvider()

    if provider == "supabase":
        from customer_support_management_api.services.storage.supabase_provider import (
            SupabaseStorageProvider,
        )

        return SupabaseStorageProvider()

    raise ValueError(
        f"Unsupported STORAGE_PROVIDER '{settings.STORAGE_PROVIDER}'. "
        "Allowed values: 'minio', 'supabase'."
    )


storage_provider: StorageProvider = _build_storage_provider()

# Keep this export for existing MinIO test fixtures and assertions.
internal_minio_client = (
    storage_provider.internal_client
    if isinstance(storage_provider, MinioStorageProvider)
    else None
)


def init_storage_buckets() -> None:
    """Initialize the active storage provider."""
    storage_provider.init_storage()


def check_storage_health() -> bool:
    """Check whether the active storage provider is reachable."""
    return storage_provider.health_check()


def _compress_image_bytes(raw_bytes: bytes) -> bytes:
    """Validate, orient, resize, and compress image bytes as WebP."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)

            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA" if "A" in img.getbands() else "RGB")

            img.thumbnail(
                (MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION),
                Image.Resampling.LANCZOS,
            )

            output_buffer = io.BytesIO()
            img.save(output_buffer, format="WEBP", quality=WEBP_QUALITY, method=4)
            return output_buffer.getvalue()
    except UnidentifiedImageError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is corrupted or not a valid image.",
        )


async def upload_ticket_images(
    files: list[UploadFile],
    folder_prefix: str,
    bucket_name: str | None = None,
) -> list[str]:
    """Validate, compress, and upload up to two images to the active provider."""
    if not files:
        return []

    if len(files) > MAX_IMAGES_PER_UPLOAD:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum {MAX_IMAGES_PER_UPLOAD} images are allowed per upload.",
        )

    uploaded_paths: list[str] = []

    try:
        for file in files:
            if file.content_type not in ALLOWED_MIME_TYPES:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Unsupported file type '{file.content_type}'. "
                        "Allowed: JPEG, PNG, WEBP."
                    ),
                )

            raw_bytes = await file.read()
            if not raw_bytes:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Uploaded image file is empty.",
                )
            if len(raw_bytes) > MAX_FILE_SIZE_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"File '{file.filename}' exceeds the 5 MB size limit.",
                )

            compressed_bytes = await asyncio.to_thread(
                _compress_image_bytes, raw_bytes
            )
            object_path = f"{folder_prefix}/{uuid.uuid4().hex}.webp"
            await storage_provider.upload_bytes(
                object_path=object_path,
                data_bytes=compressed_bytes,
                content_type="image/webp",
                bucket_name=bucket_name,
            )
            uploaded_paths.append(object_path)

        return uploaded_paths
    except Exception:
        if uploaded_paths:
            await delete_ticket_images(uploaded_paths, bucket_name=bucket_name)
        raise


def get_presigned_image_urls(
    object_paths: list[str] | None,
    bucket_name: str | None = None,
    expires_minutes: int = 60,
) -> list[str]:
    """Generate temporary browser-accessible URLs for stored object paths."""
    if not object_paths:
        return []

    return storage_provider.get_presigned_urls(
        object_paths=object_paths,
        expires_minutes=expires_minutes,
        bucket_name=bucket_name,
    )


async def delete_ticket_images(
    object_paths: list[str] | None,
    bucket_name: str | None = None,
) -> None:
    """Delete images from the active storage provider."""
    if not object_paths:
        return

    await storage_provider.delete_objects(
        object_paths=object_paths,
        bucket_name=bucket_name,
    )
