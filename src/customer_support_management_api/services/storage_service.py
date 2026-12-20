import asyncio
import io
import uuid
from datetime import timedelta
from urllib.parse import urlparse

from fastapi import HTTPException, UploadFile, status
from minio import Minio
from minio.error import S3Error
from PIL import Image, ImageOps, UnidentifiedImageError

from customer_support_management_api.core.config import settings

# Validation & Compression Constants
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB per image
MAX_IMAGES_PER_UPLOAD = 2
MAX_IMAGE_DIMENSION = 1600
WEBP_QUALITY = 82

# 1. Internal S3 client for uploads and deletions over the Docker network (minio:9000).
internal_minio_client = Minio(
    endpoint=settings.STORAGE_ENDPOINT,
    access_key=settings.STORAGE_ACCESS_KEY,
    secret_key=settings.STORAGE_SECRET_KEY,
    secure=settings.STORAGE_SECURE,
    region=settings.STORAGE_REGION,
)

# 2. Public S3 client for browser presigned URLs with the exact Host header signature.
_parsed_public = urlparse(settings.STORAGE_PUBLIC_URL)
_public_endpoint = _parsed_public.netloc or settings.STORAGE_ENDPOINT
_public_secure = _parsed_public.scheme == "https"

public_minio_client = Minio(
    endpoint=_public_endpoint,
    access_key=settings.STORAGE_ACCESS_KEY,
    secret_key=settings.STORAGE_SECRET_KEY,
    secure=_public_secure,
    region=settings.STORAGE_REGION,
)


def init_storage_buckets() -> None:
    """Verify or create the primary and test buckets at startup."""
    for bucket in (settings.STORAGE_BUCKET_NAME, settings.STORAGE_TEST_BUCKET_NAME):
        try:
            if not internal_minio_client.bucket_exists(bucket):
                internal_minio_client.make_bucket(bucket)
                print(f"[Storage] Created S3 bucket: {bucket}")
        except S3Error as err:
            print(f"[Storage] Bucket initialization error ({bucket}): {err}")
            raise


def check_storage_health() -> bool:
    """Check connectivity to the MinIO server."""
    try:
        return internal_minio_client.bucket_exists(settings.STORAGE_BUCKET_NAME)
    except S3Error:
        return False


def _compress_image_bytes(raw_bytes: bytes) -> bytes:
    """
    Verify the image, correct its EXIF orientation, resize it to at most 1600px,
    and return optimized WebP bytes.
    """
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            # Correct rotation from mobile camera photos and screenshots.
            img = ImageOps.exif_transpose(img)

            # Normalize to RGB or RGBA while preserving transparency.
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA" if "A" in img.getbands() else "RGB")

            # Downscale while preserving the aspect ratio; do not upscale.
            img.thumbnail(
                (MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS
            )

            output_buffer = io.BytesIO()
            img.save(output_buffer, format="WEBP", quality=WEBP_QUALITY, method=4)
            return output_buffer.getvalue()
    except UnidentifiedImageError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is corrupted or not a valid image.",
        )


def _put_object_sync(bucket_name: str, object_path: str, data_bytes: bytes) -> None:
    """Synchronous S3 put_object wrapper."""
    try:
        internal_minio_client.put_object(
            bucket_name=bucket_name,
            object_name=object_path,
            data=io.BytesIO(data_bytes),
            length=len(data_bytes),
            content_type="image/webp",
        )
    except S3Error as err:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to upload image to object storage: {err.code}",
        )


async def upload_ticket_images(
    files: list[UploadFile],
    folder_prefix: str,
    bucket_name: str | None = None,
) -> list[str]:
    """
    Validate, compress, and upload one or two images to S3/MinIO.

    Returns a list of object paths, such as
    ``['tickets/uuid/customer/abc.webp']``.
    """
    if not files:
        return []

    if len(files) > MAX_IMAGES_PER_UPLOAD:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum {MAX_IMAGES_PER_UPLOAD} images are allowed per upload.",
        )

    target_bucket = bucket_name or settings.STORAGE_BUCKET_NAME
    uploaded_paths: list[str] = []

    try:
        for file in files:
            # 1. Check the MIME type.
            if file.content_type not in ALLOWED_MIME_TYPES:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unsupported file type '{file.content_type}'. Allowed: JPEG, PNG, WEBP.",
                )

            # 2. Read the file and enforce the 5 MB limit; reject empty files.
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

            # 3. Compress the image with Pillow without blocking the event loop.
            compressed_bytes = await asyncio.to_thread(_compress_image_bytes, raw_bytes)

            # 4. Generate a unique path and upload the image to S3.
            object_path = f"{folder_prefix}/{uuid.uuid4().hex}.webp"
            await asyncio.to_thread(
                _put_object_sync, target_bucket, object_path, compressed_bytes
            )
            uploaded_paths.append(object_path)

        return uploaded_paths

    except Exception:
        # Roll back successful uploads if a later image fails.
        if uploaded_paths:
            await delete_ticket_images(uploaded_paths, bucket_name=target_bucket)
        raise


def get_presigned_image_urls(
    object_paths: list[str] | None,
    bucket_name: str | None = None,
    expires_minutes: int = 30,
) -> list[str]:
    """Convert stored object paths into temporary browser-accessible URLs."""
    if not object_paths:
        return []

    target_bucket = bucket_name or settings.STORAGE_BUCKET_NAME
    urls: list[str] = []

    for path in object_paths:
        url = public_minio_client.presigned_get_object(
            bucket_name=target_bucket,
            object_name=path,
            expires=timedelta(minutes=expires_minutes),
        )
        urls.append(url)

    return urls


async def delete_ticket_images(
    object_paths: list[str] | None,
    bucket_name: str | None = None,
) -> None:
    """Safely remove images from a MinIO/S3 bucket."""
    if not object_paths:
        return

    target_bucket = bucket_name or settings.STORAGE_BUCKET_NAME

    def _remove_sync():
        for path in object_paths:
            try:
                internal_minio_client.remove_object(target_bucket, path)
            except S3Error as err:
                print(f"[Storage] Warning: Could not delete {path}: {err}")

    await asyncio.to_thread(_remove_sync)
