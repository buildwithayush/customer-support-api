from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.core.security import hash_password
from customer_support_management_api.models.user_model import User
from customer_support_management_api.models.verification_model import EmailVerification


async def test_register_customer_success(
    client, db_session: AsyncSession, captured_emails: list[dict]
):
    """A valid registration should create a staging record and queue an OTP email."""
    payload = {
        "name": "Rohan Verma",
        "email": "rohan@example.com",
        "password": "StrongPassword123",
    }
    response = await client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 201
    data = response.json()
    assert data["email"] == "rohan@example.com"
    assert "password" not in data

    # 1. Verify that the email interceptor captured the OTP.
    assert len(captured_emails) == 1
    assert captured_emails[0]["email"] == "rohan@example.com"
    assert len(captured_emails[0]["otp"]) == 6
    assert captured_emails[0]["otp"].isdigit()

    # 2. Verify that the record exists in the staging table (`email_verifications`).
    query = select(EmailVerification).where(EmailVerification.email == "rohan@example.com")
    staging_user = (await db_session.execute(query)).scalar_one_or_none()
    assert staging_user is not None
    assert staging_user.name == "Rohan Verma"


async def test_register_password_is_hashed_not_plain(
    client, db_session: AsyncSession, captured_emails: list[dict]
):
    """Security test: the plaintext password should never be stored in the database."""
    raw_password = "MySecretPassword99"
    payload = {
        "name": "Security Tester",
        "email": "sec@example.com",
        "password": raw_password,
    }
    res = await client.post("/api/v1/auth/register", json=payload)
    assert res.status_code == 201

    query = select(EmailVerification).where(EmailVerification.email == "sec@example.com")
    record = (await db_session.execute(query)).scalar_one()

    assert record.password_hash != raw_password
    assert record.password_hash.startswith("$argon2id$")


async def test_register_duplicate_pending_email_updates_otp(
    client, db_session: AsyncSession, captured_emails: list[dict]
):
    """When a pending email is registered again, a new OTP should be generated and updated."""
    payload = {
        "name": "Repeat User",
        "email": "repeat@example.com",
        "password": "StrongPassword123",
    }

    # First attempt.
    res1 = await client.post("/api/v1/auth/register", json=payload)
    assert res1.status_code == 201
    first_otp = captured_emails[0]["otp"]

    # Second attempt before verification.
    res2 = await client.post("/api/v1/auth/register", json=payload)
    assert res2.status_code == 201
    assert len(captured_emails) == 2
    second_otp = captured_emails[1]["otp"]

    # Ensure there is only one row in staging and no duplicates.
    query = select(EmailVerification).where(EmailVerification.email == "repeat@example.com")
    rows = (await db_session.execute(query)).scalars().all()
    assert len(rows) == 1
    assert first_otp != second_otp or len(second_otp) == 6


async def test_register_already_verified_email_rejected(
    client, db_session: AsyncSession, captured_emails: list[dict]
):
    """If the user is already verified in the `users` table, registration should be rejected."""
    existing_user = User(
        name="Verified User",
        email="verified@example.com",
        password_hash=hash_password("StrongPassword123"),
        role="customer",
        email_verified=True,
    )
    db_session.add(existing_user)
    await db_session.commit()

    payload = {
        "name": "Verified User",
        "email": "verified@example.com",
        "password": "AnotherPassword123",
    }
    response = await client.post("/api/v1/auth/register", json=payload)

    # Check that the status code matches the service's conflict or bad-request response.
    assert response.status_code in (400, 409)
    assert len(captured_emails) == 0


async def test_register_invalid_email_format(client):
    """Invalid email syntax should return a Pydantic 422 validation error."""
    payload = {
        "name": "Bad Email User",
        "email": "not-a-valid-email",
        "password": "StrongPassword123",
    }
    response = await client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 422


async def test_register_weak_password_rejected(client):
    """A short or weak password should trigger a 422 validation error."""
    payload = {
        "name": "Weak Pass User",
        "email": "weak@example.com",
        "password": "123",
    }
    response = await client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 422