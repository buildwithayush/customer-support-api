from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.models.ticket_model import Ticket


async def test_admin_views_all_tickets_with_full_audit_details(
    client, db_session: AsyncSession, create_actor
):
    """An admin can view customer and assigned-agent details for all tickets."""
    customer, _ = await create_actor(
        "cust_adm@example.com", role="customer", name="Customer One"
    )
    agent, _ = await create_actor(
        "agent_adm@example.com", role="agent", name="Agent One"
    )
    _, admin_headers = await create_actor(
        "admin_all@example.com", role="admin", name="Super Admin"
    )

    ticket = Ticket(
        title="Audit Visibility Ticket",
        description="Checking admin full visibility.",
        status="IN_PROGRESS",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    db_session.add(ticket)
    await db_session.commit()

    res = await client.get("/api/v1/tickets/admin/all", headers=admin_headers)
    assert res.status_code == 200
    items = res.json()
    assert len(items) == 1
    assert items[0]["customer_email"] == "cust_adm@example.com"
    assert items[0]["assigned_agent_name"] == "Agent One"
    assert items[0]["assigned_agent_email"] == "agent_adm@example.com"


async def test_non_admin_forbidden_from_admin_endpoints(client, create_actor):
    """Customers and agents should receive 403 when accessing admin listing and closed-ticket routes."""
    _, cust_headers = await create_actor("cust_forbid@example.com", role="customer")
    _, agent_headers = await create_actor("agent_forbid@example.com", role="agent")

    for headers in (cust_headers, agent_headers):
        res_all = await client.get("/api/v1/tickets/admin/all", headers=headers)
        assert res_all.status_code == 403

        res_closed = await client.get("/api/v1/tickets/admin/closed", headers=headers)
        assert res_closed.status_code == 403


async def test_admin_closed_tickets_ordered_by_closed_at_ascending(
    client, db_session: AsyncSession, create_actor
):
    """GET /tickets/admin/closed should return only CLOSED tickets ordered by closed_at ascending."""
    customer, _ = await create_actor("cust_closed_sort@example.com", role="customer")
    admin, admin_headers = await create_actor("admin_sort@example.com", role="admin")

    now = datetime.now(UTC)
    older_closed = Ticket(
        title="Closed First (Older)",
        description="Closed 2 hours ago.",
        status="CLOSED",
        customer_id=customer.id,
        closed_by_admin_id=admin.id,
        closed_at=now - timedelta(hours=2),
    )
    newer_closed = Ticket(
        title="Closed Second (Newer)",
        description="Closed 10 mins ago.",
        status="CLOSED",
        customer_id=customer.id,
        closed_by_admin_id=admin.id,
        closed_at=now - timedelta(minutes=10),
    )
    open_ticket = Ticket(
        title="Still Open Ticket",
        description="Should not appear in closed list.",
        status="OPEN",
        customer_id=customer.id,
    )
    db_session.add_all([newer_closed, older_closed, open_ticket])
    await db_session.commit()

    res = await client.get("/api/v1/tickets/admin/closed", headers=admin_headers)
    assert res.status_code == 200
    closed_list = res.json()
    assert len(closed_list) == 2
    assert closed_list[0]["title"] == "Closed First (Older)"
    assert closed_list[1]["title"] == "Closed Second (Newer)"


async def test_admin_approves_processed_ticket_to_closed(
    client, db_session: AsyncSession, create_actor
):
    """Approving a PROCESSED ticket should set its status to CLOSED and save the audit fields."""
    customer, _ = await create_actor("cust_approve@example.com", role="customer")
    agent, _ = await create_actor("agent_approve@example.com", role="agent")
    admin, admin_headers = await create_actor("admin_approve@example.com", role="admin")

    ticket = Ticket(
        title="Ready For Admin Approval",
        description="Agent attached valid resolution proof.",
        status="PROCESSED",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
        resolution_note="Refund processed and receipt attached.",
        resolution_images=["tickets/sample/agent/proof.webp"],
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    res = await client.post(
        f"/api/v1/tickets/admin/{ticket.id}/review",
        json={
            "decision": "APPROVE",
            "review_note": "Verified screenshot, closing ticket.",
        },
        headers=admin_headers,
    )

    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "CLOSED"
    assert data["closed_by_admin_id"] == str(admin.id)
    assert data["closed_at"] is not None
    assert data["admin_review_note"] == "Verified screenshot, closing ticket."


async def test_admin_rejects_processed_ticket_to_reopened_retaining_proof(
    client, db_session: AsyncSession, create_actor
):
    """Rejecting a ticket should set it to REOPENED and retain the existing proof images for audit purposes."""
    customer, _ = await create_actor("cust_reject@example.com", role="customer")
    agent, _ = await create_actor("agent_reject@example.com", role="agent")
    _, admin_headers = await create_actor("admin_reject@example.com", role="admin")

    original_proofs = ["tickets/sample/agent/blurry_proof.webp"]
    ticket = Ticket(
        title="Incomplete Fix Ticket",
        description="Customer issue still persists.",
        status="PROCESSED",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
        resolution_note="Marked done without full check.",
        resolution_images=original_proofs,
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    res = await client.post(
        f"/api/v1/tickets/admin/{ticket.id}/review",
        json={
            "decision": "REJECT",
            "review_note": "Screenshot is blurry, please re-verify.",
        },
        headers=admin_headers,
    )

    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "REOPENED"
    assert data["closed_at"] is None
    assert data["admin_review_note"] == "Screenshot is blurry, please re-verify."

    # Verify that the proof reference is retained in the database for audit history
    updated = (
        await db_session.execute(select(Ticket).where(Ticket.id == ticket.id))
    ).scalar_one()
    assert updated.resolution_images == original_proofs
