from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from customer_support_management_api.api.v1.routes import auth_routes
from customer_support_management_api.core.config import settings
from customer_support_management_api.core.database import Base, get_db
from customer_support_management_api.main import app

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

    def mock_send_otp_email(recipient_email: str, otp: str, user_name: str) -> None:
        sent_messages.append(
            {
                "email": recipient_email,
                "otp": otp,
                "name": user_name,
            }
        )

    monkeypatch.setattr(auth_routes, "send_otp_email", mock_send_otp_email)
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
