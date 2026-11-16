from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.models.user_model import User
from customer_support_management_api.models.verification_model import EmailVerification


async def test_verify_email_success_and_atomic_cleanup(
    client, db_session: AsyncSession, captured_emails: list[dict]
):
    """
    A valid OTP should:
    1. Return a JWT access token.
    2. Create a user in the `users` table (`email_verified=True`).
    3. Delete (consume) the staging record from `email_verifications`.
    """
    # 1. Register user
    await client.post(
        "/api/v1/auth/register",
        json={
            "name": "Priya Nair",
            "email": "priya@example.com",
            "password": "StrongPassword123",
        },
    )
    otp = captured_emails[0]["otp"]

    # 2. Verify OTP
    res = await client.post(
        "/api/v1/auth/verify-email",
        json={"email": "priya@example.com", "otp": otp},
    )

    assert res.status_code == 200
    data = res.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["user"]["email"] == "priya@example.com"
    assert data["user"]["role"] == "customer"
    assert data["user"]["email_verified"] is True

    # 3. Atomic Check A: Permanent user exists in `users` table
    user_query = select(User).where(User.email == "priya@example.com")
    permanent_user = (await db_session.execute(user_query)).scalar_one_or_none()
    assert permanent_user is not None
    assert permanent_user.email_verified is True

    # 4. Atomic Check B: Staging record consumed/deleted from `email_verifications`
    staging_query = select(EmailVerification).where(
        EmailVerification.email == "priya@example.com"
    )
    staging_record = (await db_session.execute(staging_query)).scalar_one_or_none()
    assert staging_record is None


async def test_verify_email_incorrect_otp(
    client, db_session: AsyncSession, captured_emails: list[dict]
):
    """Reject an incorrect OTP and ensure that no user is created."""
    await client.post(
        "/api/v1/auth/register",
        json={
            "name": "Wrong OTP User",
            "email": "wrongotp@example.com",
            "password": "StrongPassword123",
        },
    )
    real_otp = captured_emails[0]["otp"]
    fake_otp = "000000" if real_otp != "000000" else "111111"

    res = await client.post(
        "/api/v1/auth/verify-email",
        json={"email": "wrongotp@example.com", "otp": fake_otp},
    )

    assert res.status_code == 400
    assert res.json()["detail"] == "Invalid OTP"

    # The user should not be created in the permanent users table.
    user_query = select(User).where(User.email == "wrongotp@example.com")
    assert (await db_session.execute(user_query)).scalar_one_or_none() is None


async def test_verify_email_expired_otp_rejected(
    client, db_session: AsyncSession, captured_emails: list[dict]
):
    """Reject an expired OTP and clean up its staging record."""
    await client.post(
        "/api/v1/auth/register",
        json={
            "name": "Expired User",
            "email": "expired@example.com",
            "password": "StrongPassword123",
        },
    )
    otp = captured_emails[0]["otp"]

    # Manually expire the staging record in the database.
    query = select(EmailVerification).where(
        EmailVerification.email == "expired@example.com"
    )
    record = (await db_session.execute(query)).scalar_one()
    record.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db_session.commit()

    # Attempt verification after expiration.
    res = await client.post(
        "/api/v1/auth/verify-email",
        json={"email": "expired@example.com", "otp": otp},
    )

    assert res.status_code == 400
    assert "expired" in res.json()["detail"].lower()

    # Check that the staging record was cleaned up.
    expired_check = (await db_session.execute(query)).scalar_one_or_none()
    assert expired_check is None


async def test_verify_email_already_used_otp_rejected(
    client, captured_emails: list[dict]
):
    """Prevent replay attacks by rejecting an OTP that has already been used."""
    await client.post(
        "/api/v1/auth/register",
        json={
            "name": "Replay User",
            "email": "replay@example.com",
            "password": "StrongPassword123",
        },
    )
    otp = captured_emails[0]["otp"]

    # First verification succeeds
    res1 = await client.post(
        "/api/v1/auth/verify-email",
        json={"email": "replay@example.com", "otp": otp},
    )
    assert res1.status_code == 200

    # Second attempt with same OTP must fail
    res2 = await client.post(
        "/api/v1/auth/verify-email",
        json={"email": "replay@example.com", "otp": otp},
    )
    assert res2.status_code == 400


async def test_verify_email_old_otp_rejected_after_resend(
    client, captured_emails: list[dict]
):
    """After an OTP is resent, reject the old OTP and accept the new one."""
    payload = {
        "name": "Resend Tester",
        "email": "resend@example.com",
        "password": "StrongPassword123",
    }

    # First registration.
    await client.post("/api/v1/auth/register", json=payload)
    old_otp = captured_emails[0]["otp"]

    # Second registration (resend).
    await client.post("/api/v1/auth/register", json=payload)
    new_otp = captured_emails[1]["otp"]

    # Try the old OTP if the regenerated OTP is different.
    if old_otp != new_otp:
        res_old = await client.post(
            "/api/v1/auth/verify-email",
            json={"email": "resend@example.com", "otp": old_otp},
        )
        assert res_old.status_code == 400

    # New OTP succeeds
    res_new = await client.post(
        "/api/v1/auth/verify-email",
        json={"email": "resend@example.com", "otp": new_otp},
    )
    assert res_new.status_code == 200


async def test_verify_email_nonexistent_email(client):
    """Return a 400 error when verification is requested without a pending registration."""
    res = await client.post(
        "/api/v1/auth/verify-email",
        json={"email": "ghost@example.com", "otp": "123456"},
    )
    assert res.status_code == 400
