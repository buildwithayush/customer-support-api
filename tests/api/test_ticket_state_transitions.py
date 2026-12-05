from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.models.ticket_model import Ticket


async def test_reject_direct_open_to_closed_bypass(
    client, db_session: AsyncSession, create_actor
):
    """State guard: An admin cannot move an OPEN ticket directly to CLOSED without agent processing."""
    customer, _ = await create_actor("cust_fsm1@example.com", role="customer")
    _, admin_headers = await create_actor("admin_fsm1@example.com", role="admin")

    ticket = Ticket(
        title="Unprocessed Open Ticket",
        description="Cannot jump directly from OPEN to CLOSED.",
        status="OPEN",
        customer_id=customer.id,
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    res = await client.post(
        f"/api/v1/tickets/admin/{ticket.id}/review",
        json={"decision": "APPROVE", "review_note": "Trying to bypass agent work."},
        headers=admin_headers,
    )
    assert res.status_code == 400
    assert "processed" in res.json()["detail"].lower()


async def test_reject_resolving_already_closed_ticket(
    client, db_session: AsyncSession, create_actor, valid_image_bytes: bytes
):
    """State guard: A CLOSED ticket cannot be moved back to PROCESSED."""
    customer, _ = await create_actor("cust_fsm2@example.com", role="customer")
    agent, agent_headers = await create_actor("agent_fsm2@example.com", role="agent")

    ticket = Ticket(
        title="Permanently Closed Ticket",
        description="Already verified and closed.",
        status="CLOSED",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    res = await client.post(
        f"/api/v1/tickets/{ticket.id}/resolve",
        data={"resolution_note": "Trying to re-process a closed ticket."},
        files=[("resolution_images", ("proof.png", valid_image_bytes, "image/png"))],
        headers=agent_headers,
    )
    assert res.status_code == 400
    assert "closed" in res.json()["detail"].lower()


async def test_reject_duplicate_resolution_on_processed_ticket(
    client, db_session: AsyncSession, create_actor, valid_image_bytes: bytes
):
    """State guard: A duplicate resolution cannot be submitted for a ticket already in PROCESSED status."""
    customer, _ = await create_actor("cust_fsm3@example.com", role="customer")
    agent, agent_headers = await create_actor("agent_fsm3@example.com", role="agent")

    ticket = Ticket(
        title="Already Processed Ticket",
        description="Waiting for admin review.",
        status="PROCESSED",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
        resolution_note="Initial resolution note.",
        resolution_images=["tickets/sample/agent/initial.webp"],
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    res = await client.post(
        f"/api/v1/tickets/{ticket.id}/resolve",
        data={
            "resolution_note": "Submitting duplicate resolution while pending review."
        },
        files=[("resolution_images", ("dup.png", valid_image_bytes, "image/png"))],
        headers=agent_headers,
    )
    assert res.status_code == 400
    assert "processed" in res.json()["detail"].lower()


async def test_reopened_ticket_rework_to_processed_and_closed(
    client, db_session: AsyncSession, create_actor, valid_image_bytes: bytes
):
    """Full rework flow: REOPENED -> IN_PROGRESS (agent re-resolves -> PROCESSED) -> admin approves -> CLOSED."""
    customer, _ = await create_actor("cust_fsm4@example.com", role="customer")
    agent, agent_headers = await create_actor("agent_fsm4@example.com", role="agent")
    _, admin_headers = await create_actor("admin_fsm4@example.com", role="admin")

    ticket = Ticket(
        title="Reopened Rework Ticket",
        description="Admin rejected blurry screenshot earlier.",
        status="REOPENED",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
        resolution_note="Old blurry proof note.",
        resolution_images=["tickets/sample/agent/old.webp"],
        admin_review_note="Please upload a clear screenshot.",
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    # 1. The agent resubmits clear proof, changing the status to PROCESSED
    resolve_res = await client.post(
        f"/api/v1/tickets/{ticket.id}/resolve",
        data={
            "resolution_note": "Uploaded high-resolution payment confirmation screenshot."
        },
        files=[
            ("resolution_images", ("clear_proof.png", valid_image_bytes, "image/png"))
        ],
        headers=agent_headers,
    )
    assert resolve_res.status_code == 200
    assert resolve_res.json()["status"] == "PROCESSED"

    # 2. The admin reviews and approves, changing the status to CLOSED
    review_res = await client.post(
        f"/api/v1/tickets/admin/{ticket.id}/review",
        json={"decision": "APPROVE", "review_note": "Clear screenshot verified."},
        headers=admin_headers,
    )
    assert review_res.status_code == 200
    assert review_res.json()["status"] == "CLOSED"
