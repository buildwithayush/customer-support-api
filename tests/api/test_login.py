from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.core.security import hash_password
from customer_support_management_api.models.user_model import User


async def test_login_success_returns_jwt(client, db_session: AsyncSession):
    """Verify that a user with valid credentials receives a 200 OK response and a JWT token."""
    user = User(
        name="Amit Sharma",
        email="amit@example.com",
        password_hash=hash_password("ValidPass123"),
        role="customer",
        email_verified=True,
    )
    db_session.add(user)
    await db_session.commit()

    res = await client.post(
        "/api/v1/auth/login",
        json={"email": "amit@example.com", "password": "ValidPass123"},
    )

    assert res.status_code == 200
    data = res.json()
    assert "access_token" in data
    assert isinstance(data["access_token"], str)
    assert len(data["access_token"]) > 20
    assert data["token_type"] == "bearer"


async def test_login_wrong_password_unauthorized(client, db_session: AsyncSession):
    """When an incorrect password is provided, a 401 Unauthorized response should be returned."""
    user = User(
        name="Amit Sharma",
        email="amit@example.com",
        password_hash=hash_password("ValidPass123"),
        role="customer",
        email_verified=True,
    )
    db_session.add(user)
    await db_session.commit()

    res = await client.post(
        "/api/v1/auth/login",
        json={"email": "amit@example.com", "password": "WrongPassword999"},
    )

    assert res.status_code == 401
    assert res.json()["detail"] == "Invalid email or password"


async def test_login_nonexistent_email_unauthorized(client):
    """A non-existent email should also return a generic 401 Unauthorized response."""
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "SomePassword123"},
    )

    assert res.status_code == 401
    assert res.json()["detail"] == "Invalid email or password"


async def test_login_unverified_account_rejected(
    client, db_session: AsyncSession, captured_emails: list[dict]
):
    """An account that is not yet verified (OTP not confirmed) should be rejected from logging in."""
    # Only registered, not yet verified
    await client.post(
        "/api/v1/auth/register",
        json={
            "name": "Unverified User",
            "email": "pending@example.com",
            "password": "PendingPassword123",
        },
    )

    res = await client.post(
        "/api/v1/auth/login",
        json={"email": "pending@example.com", "password": "PendingPassword123"},
    )

    assert res.status_code == 401


async def test_login_response_never_leaks_password(client, db_session: AsyncSession):
    """Security test: the login response body must never expose the password or password_hash."""
    user = User(
        name="Safe User",
        email="safe@example.com",
        password_hash=hash_password("SafePass123"),
        role="customer",
        email_verified=True,
    )
    db_session.add(user)
    await db_session.commit()

    res = await client.post(
        "/api/v1/auth/login",
        json={"email": "safe@example.com", "password": "SafePass123"},
    )

    assert res.status_code == 200
    response_text = res.text.lower()
    assert "safepass123" not in response_text
    assert "password_hash" not in response_text
    assert "$argon2id$" not in response_text