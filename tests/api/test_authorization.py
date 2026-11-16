import base64
import json
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.core.security import (
    create_access_token,
    hash_password,
)
from customer_support_management_api.models.user_model import User


async def _create_user_and_token(
    db_session: AsyncSession, email: str, role: str
) -> str:
    """Helper that creates a user with the given role in the database and returns a valid JWT."""
    user = User(
        name=f"{role.capitalize()} User",
        email=email,
        password_hash=hash_password("StrongPass123"),
        role=role,
        email_verified=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    return create_access_token(
        data={"sub": str(user.id), "role": user.role, "email": user.email}
    )


async def test_me_without_token_rejected(client):
    """Accessing /me without an Authorization header should return a 401/403 error."""
    res = await client.get("/api/v1/auth/me")
    assert res.status_code in (401, 403)


async def test_me_with_valid_token_success(client, db_session: AsyncSession):
    """Calling /me with a valid Bearer token should return the user profile."""
    token = await _create_user_and_token(db_session, "customer@example.com", "customer")
    headers = {"Authorization": f"Bearer {token}"}

    res = await client.get("/api/v1/auth/me", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["email"] == "customer@example.com"
    assert data["role"] == "customer"
    assert "password_hash" not in data


async def test_me_with_expired_jwt_unauthorized(client, db_session: AsyncSession):
    """Sending an expired JWT should return 401 Unauthorized."""
    user = User(
        name="Expired Token User",
        email="expired_jwt@example.com",
        password_hash=hash_password("StrongPass123"),
        role="customer",
        email_verified=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    expired_token = create_access_token(
        data={"sub": str(user.id), "role": "customer"},
        expires_delta=timedelta(minutes=-5),  # Already expired 5 mins ago
    )
    headers = {"Authorization": f"Bearer {expired_token}"}

    res = await client.get("/api/v1/auth/me", headers=headers)
    assert res.status_code == 401


async def test_jwt_role_tampering_prevented(client, db_session: AsyncSession):
    """
    Security test: if the customer token payload is tampered to change the role to
    'admin', the signature should fail and the request should return 401 Unauthorized.
    """
    valid_customer_token = await _create_user_and_token(
        db_session, "hacker@example.com", "customer"
    )
    header_b64, payload_b64, signature_b64 = valid_customer_token.split(".")

    # Decode payload & escalate role to admin
    padded = payload_b64 + "=" * (-len(payload_b64) % 4)
    payload_data = json.loads(base64.urlsafe_b64decode(padded))
    payload_data["role"] = "admin"

    tampered_payload_b64 = (
        base64.urlsafe_b64encode(json.dumps(payload_data).encode()).decode().rstrip("=")
    )
    forged_token = f"{header_b64}.{tampered_payload_b64}.{signature_b64}"

    res = await client.get(
        "/api/v1/auth/admin-dashboard",
        headers={"Authorization": f"Bearer {forged_token}"},
    )
    assert res.status_code == 401


async def test_agent_dashboard_customer_forbidden(client, db_session: AsyncSession):
    """A customer token should not be allowed to access the agent dashboard; it should return 403 Forbidden."""
    token = await _create_user_and_token(db_session, "cust1@example.com", "customer")
    res = await client.get(
        "/api/v1/auth/agent-dashboard",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 403


async def test_agent_dashboard_agent_allowed(client, db_session: AsyncSession):
    """An agent token should be allowed to access the agent dashboard and return 200 OK."""
    token = await _create_user_and_token(db_session, "agent1@example.com", "agent")
    res = await client.get(
        "/api/v1/auth/agent-dashboard",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200
    assert res.json()["role"] == "agent"


async def test_admin_dashboard_customer_forbidden(client, db_session: AsyncSession):
    """A customer token should not be allowed to access the admin dashboard; it should return 403 Forbidden."""
    token = await _create_user_and_token(db_session, "cust2@example.com", "customer")
    res = await client.get(
        "/api/v1/auth/admin-dashboard",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 403


async def test_admin_dashboard_agent_forbidden(client, db_session: AsyncSession):
    """An agent token should not be allowed to access the admin dashboard; it should return 403 Forbidden."""
    token = await _create_user_and_token(db_session, "agent2@example.com", "agent")
    res = await client.get(
        "/api/v1/auth/admin-dashboard",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 403


async def test_admin_dashboard_admin_allowed(client, db_session: AsyncSession):
    """An admin token should be allowed to access the admin dashboard and return 200 OK."""
    token = await _create_user_and_token(db_session, "admin1@example.com", "admin")
    res = await client.get(
        "/api/v1/auth/admin-dashboard",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200
    assert res.json()["role"] == "admin"
