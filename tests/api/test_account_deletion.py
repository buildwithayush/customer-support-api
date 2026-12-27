from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.models.ticket_model import Ticket
from customer_support_management_api.models.verification_model import EmailVerification


async def test_customer_deletes_account_with_valid_otp(
    client, db_session: AsyncSession, create_actor, captured_emails: list[dict]
):
    """
    Full Flow: Request OTP -> Confirm DELETE_ACCOUNT -> Soft delete + PII anonymize
    -> Staging record deleted -> Old JWT immediately blocked.
    """
    user, headers = await create_actor("del_cust@example.com", role="customer")
    original_id = user.id
    original_email = user.email

    # 1. Request account deletion OTP
    req_res = await client.post("/api/v1/auth/me/delete-request", headers=headers)
    assert req_res.status_code == 200
    assert len(captured_emails) == 1
    assert captured_emails[0]["purpose"] == "DELETE_ACCOUNT"
    otp_code = captured_emails[0]["otp"]

    # 2. Confirm deletion with OTP
    del_res = await client.request(
        "DELETE",
        "/api/v1/auth/me",
        json={"otp": otp_code},
        headers=headers,
    )
    assert del_res.status_code == 200

    # 3. Verify DB state: deactivated & PII anonymized
    await db_session.refresh(user)
    assert user.is_active is False
    assert user.name == "Deleted User"
    assert user.email == f"deleted_{original_id}@deleted.local"

    # 4. Verify staging record cleaned up
    staging = (
        await db_session.execute(
            select(EmailVerification).where(EmailVerification.email == original_email)
        )
    ).scalar_one_or_none()
    assert staging is None

    # 5. Old JWT must no longer work
    me_res = await client.get("/api/v1/auth/me", headers=headers)
    assert me_res.status_code in (401, 403)


async def test_agent_deletion_releases_active_tickets_to_pool(
    client, db_session: AsyncSession, create_actor, captured_emails: list[dict]
):
    """
    Deleting an agent should return their IN_PROGRESS and REOPENED tickets to
    the OPEN pool while leaving CLOSED tickets untouched for audit purposes.
    """
    customer, _ = await create_actor("cust_del_agent@example.com", role="customer")
    agent, agent_headers = await create_actor("agent_del@example.com", role="agent")

    t_in_progress = Ticket(
        title="Active Ticket",
        description="Should return to pool.",
        status="IN_PROGRESS",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    t_reopened = Ticket(
        title="Reopened Ticket",
        description="Should also return to pool.",
        status="REOPENED",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    t_closed = Ticket(
        title="Closed Ticket",
        description="Must stay CLOSED.",
        status="CLOSED",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    db_session.add_all([t_in_progress, t_reopened, t_closed])
    await db_session.commit()

    await client.post("/api/v1/auth/me/delete-request", headers=agent_headers)
    otp_code = captured_emails[0]["otp"]

    del_res = await client.request(
        "DELETE",
        "/api/v1/auth/me",
        json={"otp": otp_code},
        headers=agent_headers,
    )
    assert del_res.status_code == 200

    await db_session.refresh(t_in_progress)
    await db_session.refresh(t_reopened)
    await db_session.refresh(t_closed)

    assert t_in_progress.status == "OPEN"
    assert t_in_progress.assigned_agent_id is None
    assert t_reopened.status == "OPEN"
    assert t_reopened.assigned_agent_id is None
    assert t_closed.status == "CLOSED"
    assert t_closed.assigned_agent_id == agent.id


async def test_delete_account_rejects_wrong_otp(
    client, db_session: AsyncSession, create_actor, captured_emails: list[dict]
):
    """The account should remain active when an incorrect OTP is provided."""
    user, headers = await create_actor("del_wrong@example.com", role="customer")

    await client.post("/api/v1/auth/me/delete-request", headers=headers)
    assert len(captured_emails) == 1

    del_res = await client.request(
        "DELETE",
        "/api/v1/auth/me",
        json={"otp": "000000" if captured_emails[0]["otp"] != "000000" else "999999"},
        headers=headers,
    )
    assert del_res.status_code == 400

    await db_session.refresh(user)
    assert user.is_active is True
    assert user.email == "del_wrong@example.com"


async def test_delete_account_blocks_cross_purpose_otp(
    client, db_session: AsyncSession, create_actor, captured_emails: list[dict]
):
    """A RESET_PASSWORD OTP must not be accepted for account deletion."""
    user, headers = await create_actor("del_cross@example.com", role="customer")

    await client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    reset_otp = captured_emails[0]["otp"]

    del_res = await client.request(
        "DELETE",
        "/api/v1/auth/me",
        json={"otp": reset_otp},
        headers=headers,
    )
    assert del_res.status_code == 400

    await db_session.refresh(user)
    assert user.is_active is True


async def test_delete_account_requires_authentication(client):
    """Both deletion endpoints should reject requests without a JWT."""
    req_res = await client.post("/api/v1/auth/me/delete-request")
    assert req_res.status_code in (401, 403)

    del_res = await client.request("DELETE", "/api/v1/auth/me", json={"otp": "123456"})
    assert del_res.status_code in (401, 403)
