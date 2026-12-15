from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.models.ticket_model import Ticket
from customer_support_management_api.models.user_model import User
from customer_support_management_api.models.verification_model import (
    EmailVerification,
)

# ==========================================
# 1. ADMIN AGENT INVITE & ONBOARDING
# ==========================================


async def test_admin_invites_agent_and_agent_completes_onboarding(
    client, db_session: AsyncSession, create_actor, captured_emails: list[dict]
):
    """
    Why: Verify full admin-driven agent onboarding flow:
    Admin invite -> OTP email -> Agent sets password -> Active 'agent' user created & staging deleted.
    """
    _, admin_headers = await create_actor("admin_inv@example.com", role="admin")

    # 1. Admin invites new agent
    invite_res = await client.post(
        "/api/v1/auth/admin/agents/invite",
        json={"name": "Priya Agent", "email": "priya@example.com"},
        headers=admin_headers,
    )
    assert invite_res.status_code == 201
    assert len(captured_emails) == 1
    assert captured_emails[0]["purpose"] == "AGENT_INVITE"
    otp_code = captured_emails[0]["otp"]

    # 2. Agent accepts invite and sets password
    accept_res = await client.post(
        "/api/v1/auth/agents/accept-invite",
        json={
            "email": "priya@example.com",
            "otp": otp_code,
            "password": "AgentSecurePass123",
        },
    )
    assert accept_res.status_code == 201
    assert "access_token" in accept_res.json()

    # 3. Verify DB state: User created with role='agent' & staging cleaned up
    agent_user = (
        await db_session.execute(
            select(User).where(User.email == "priya@example.com")
        )
    ).scalar_one()
    assert agent_user.role == "agent"
    assert agent_user.is_active is True

    staging_left = (
        await db_session.execute(
            select(EmailVerification).where(
                EmailVerification.email == "priya@example.com"
            )
        )
    ).scalar_one_or_none()
    assert staging_left is None


async def test_non_admin_forbidden_from_inviting_agent(client, create_actor):
    """Why: Privilege escalation guard - A customer or agent must not be able to invite a new agent."""
    _, cust_headers = await create_actor("cust_inv@example.com", role="customer")
    _, agent_headers = await create_actor("agent_inv@example.com", role="agent")

    for headers in (cust_headers, agent_headers):
        res = await client.post(
            "/api/v1/auth/admin/agents/invite",
            json={"name": "Unauthorized Hire", "email": "hire@example.com"},
            headers=headers,
        )
        assert res.status_code == 403


async def test_invite_rejects_already_registered_email(client, create_actor):
    """Why: Duplicate identity prevention - Invitations for an email already registered to a user must be blocked."""
    await create_actor("existing@example.com", role="customer")
    _, admin_headers = await create_actor("admin_dup@example.com", role="admin")

    res = await client.post(
        "/api/v1/auth/admin/agents/invite",
        json={"name": "Duplicate User", "email": "existing@example.com"},
        headers=admin_headers,
    )
    assert res.status_code == 400
    assert "already exists" in res.json()["detail"].lower()


async def test_cross_purpose_otp_misuse_blocked(
    client, create_actor, captured_emails: list[dict]
):
    """
    Why: Cross-flow security test - An agent invite cannot be accepted using a password-reset
    OTP because the staging table strictly validates the OTP purpose.
    """
    user, _ = await create_actor("cross_user@example.com", role="customer")

    # User requests password reset OTP (purpose='RESET_PASSWORD')
    await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": user.email},
    )
    reset_otp = captured_emails[0]["otp"]

    # Try feeding that OTP into accept-invite endpoint
    res = await client.post(
        "/api/v1/auth/agents/accept-invite",
        json={
            "email": user.email,
            "otp": reset_otp,
            "password": "NewPassword123",
        },
    )
    assert res.status_code == 400


# ==========================================
# 2. FORGOT & RESET PASSWORD
# ==========================================

async def test_forgot_and_reset_password_full_flow(
    client, create_actor, captured_emails: list[dict]
):
    """
    Why: End-to-end password recovery check:
    Forgot OTP -> Reset password -> Old password fails login -> New password succeeds login.
    """
    user, _ = await create_actor("recover@example.com", role="customer")

    forgot_res = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": user.email},
    )
    assert forgot_res.status_code == 200
    assert len(captured_emails) == 1
    assert captured_emails[0]["purpose"] == "RESET_PASSWORD"
    otp_code = captured_emails[0]["otp"]

    reset_res = await client.post(
        "/api/v1/auth/reset-password",
        json={
            "email": user.email,
            "otp": otp_code,
            "new_password": "BrandNewPassword999",
        },
    )
    assert reset_res.status_code == 200

    # Old password must fail
    old_login = await client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": "StrongPass123"},
    )
    assert old_login.status_code == 401

    # New password must succeed
    new_login = await client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": "BrandNewPassword999"},
    )
    assert new_login.status_code == 200
    assert "access_token" in new_login.json()

async def test_forgot_password_anti_enumeration_on_unknown_email(
    client, captured_emails: list[dict]
):
    """
    Why: Anti-enumeration security - An unknown email must receive the same generic 200 OK
    response so attackers cannot discover valid emails and no email is sent.
    """
    res = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "ghost_user@example.com"},
    )
    assert res.status_code == 200
    assert captured_emails == []    

# ==========================================
# 3. AGENT DEACTIVATION & TICKET RELEASE
# ==========================================

async def test_admin_deactivates_agent_and_releases_active_tickets(
    client, db_session: AsyncSession, create_actor
):
    """
    Why: Offboarding integrity - Deactivating an agent must release its active
    (IN_PROGRESS and REOPENED) tickets back to the OPEN pool while keeping CLOSED tickets unchanged.
    """
    customer, _ = await create_actor("cust_offboard@example.com", role="customer")
    agent, _ = await create_actor("agent_offboard@example.com", role="agent")
    _, admin_headers = await create_actor("admin_offboard@example.com", role="admin")

    t_in_progress = Ticket(
        title="Active Ticket 1",
        description="Should return to OPEN pool.",
        status="IN_PROGRESS",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    t_reopened = Ticket(
        title="Reopened Ticket 2",
        description="Should also return to OPEN pool.",
        status="REOPENED",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    t_closed = Ticket(
        title="Historical Closed Ticket",
        description="Must stay CLOSED for audit.",
        status="CLOSED",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    db_session.add_all([t_in_progress, t_reopened, t_closed])
    await db_session.commit()

    res = await client.patch(
        f"/api/v1/auth/admin/agents/{agent.id}/deactivate",
        headers=admin_headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["is_active"] is False
    assert body["released_tickets_count"] == 2

    # Refresh tickets and verify states
    await db_session.refresh(t_in_progress)
    await db_session.refresh(t_reopened)
    await db_session.refresh(t_closed)

    assert t_in_progress.status == "OPEN"
    assert t_in_progress.assigned_agent_id is None
    assert t_reopened.status == "OPEN"
    assert t_reopened.assigned_agent_id is None
    assert t_closed.status == "CLOSED"
    assert t_closed.assigned_agent_id == agent.id


async def test_deactivated_agent_existing_jwt_immediately_blocked(
    client, create_actor
):
    """
    Why: Immediate session revocation - After deactivation, a previously issued valid JWT
    must immediately receive a 403 Forbidden response.
    """
    agent, agent_headers = await create_actor("agent_revoke@example.com", role="agent")
    _, admin_headers = await create_actor("admin_revoke@example.com", role="admin")

    # Before deactivation: agent can access pool
    before_res = await client.get("/api/v1/tickets/pool", headers=agent_headers)
    assert before_res.status_code == 200

    # Admin deactivates agent
    deact_res = await client.patch(
        f"/api/v1/auth/admin/agents/{agent.id}/deactivate",
        headers=admin_headers,
    )
    assert deact_res.status_code == 200

    # After deactivation: same token must be rejected immediately
    after_res = await client.get("/api/v1/tickets/pool", headers=agent_headers)
    assert after_res.status_code == 403
    assert "deactivated" in after_res.json()["detail"].lower()    