import io
from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from minio.deleteobjects import DeleteObject
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from customer_support_management_api.api.v1.routes import auth_routes
from customer_support_management_api.core.config import settings
from customer_support_management_api.core.database import Base, get_db
from customer_support_management_api.core.rate_limiter import limiter
from customer_support_management_api.core.security import (
    create_access_token,
    hash_password,
)
from customer_support_management_api.main import app
from customer_support_management_api.models.user_model import User
from customer_support_management_api.services import auth_service
from customer_support_management_api.services.storage_service import (
    internal_minio_client,
)

# Disable in-memory rate limits for tests; rate-limit tests can enable them explicitly.
limiter.enabled = False

# 1. Isolated test engine
test_engine = create_async_engine(
    settings.TEST_DATABASE_URL,
    echo=False,
    poolclass=NullPool,
)

TestingSessionLocal = async_sessionmaker(
    bind=test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


# 2. Clean database tables for each test
@pytest.fixture(autouse=True)
async def setup_test_db():
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


# 3. Database session fixture for direct database assertions
@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession]:
    async with TestingSessionLocal() as session:
        yield session


# 4. Email and OTP interceptor fixture
@pytest.fixture
def captured_emails(monkeypatch) -> list[dict]:
    """
    Intercepts the `send_otp_email` function called from BackgroundTasks so tests can
    capture and verify OTPs without needing an SMTP connection.
    """
    sent_messages: list[dict] = []

    def mock_send_otp_email(recipient_email: str, otp: str, user_name: str, purpose: str = "REGISTER_CUSTOMER") -> None:
        sent_messages.append(
            {
                "email": recipient_email,
                "otp": otp,
                "name": user_name,
                "purpose": purpose,
            }
        )

    monkeypatch.setattr(auth_routes, "send_otp_email", mock_send_otp_email)
    monkeypatch.setattr(auth_service, "send_otp_email", mock_send_otp_email)
    return sent_messages


# 5. Async HTTP test client with database override
@pytest.fixture
async def client():
    async def override_get_db():
        async with TestingSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as ac:
        yield ac

    app.dependency_overrides.clear()


# 6. Isolated MinIO test bucket with automatic cleanup for every test
@pytest.fixture(autouse=True)
def isolate_test_minio_bucket():

    test_bucket = settings.STORAGE_TEST_BUCKET_NAME
    assert internal_minio_client is not None
    if not internal_minio_client.bucket_exists(test_bucket):
        internal_minio_client.make_bucket(test_bucket)

    original_bucket = settings.STORAGE_BUCKET_NAME
    settings.STORAGE_BUCKET_NAME = test_bucket

    yield test_bucket

    # Teardown: Delete all uploaded objects from the test bucket
    objects = [
        DeleteObject(obj.object_name)
        for obj in internal_minio_client.list_objects(test_bucket, recursive=True)
        if obj.object_name is not None
    ]
    if objects:
        list(internal_minio_client.remove_objects(test_bucket, objects))

    settings.STORAGE_BUCKET_NAME = original_bucket


# 7. Real valid PNG image bytes fixture (for Pillow and MinIO tests)
@pytest.fixture
def valid_image_bytes() -> bytes:
    img = Image.new("RGB", (120, 120), color=(45, 110, 220))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# 8. Reusable User + Auth Header Factory Fixture
@pytest.fixture
def create_actor(db_session: AsyncSession):
    async def _factory(
        email: str,
        role: str = "customer",
        name: str | None = None,
    ) -> tuple[User, dict[str, str]]:
        user = User(
            name=name or f"{role.capitalize()} User",
            email=email,
            password_hash=hash_password("StrongPass123"),
            role=role,
            email_verified=True,
        )
        db_session.add(user)
        await db_session.commit()
        await db_session.refresh(user)

        token = create_access_token(
            data={"sub": str(user.id), "role": user.role, "email": user.email}
        )
        headers = {"Authorization": f"Bearer {token}"}
        return user, headers

    return _factory
