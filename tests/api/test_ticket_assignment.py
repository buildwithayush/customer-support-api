import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.models.ticket_model import Ticket


async def test_claim_unassigned_ticket_success(
    client, db_session: AsyncSession, create_actor
):
    """When an eligible agent claims an open ticket, IN_PROGRESS and assigned_at should be saved."""
    customer, _ = await create_actor("cust_claim@example.com", role="customer")
    agent, agent_headers = await create_actor("agent_claim@example.com", role="agent")

    ticket = Ticket(
        title="Claimable Ticket",
        description="Waiting for an agent to claim.",
        status="OPEN",
        customer_id=customer.id,
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    res = await client.post(
        f"/api/v1/tickets/{ticket.id}/assign",
        headers=agent_headers,
    )

    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "IN_PROGRESS"
    assert data["assigned_agent_id"] == str(agent.id)
    assert data["assigned_at"] is not None


async def test_claim_already_assigned_ticket_conflict(
    client, db_session: AsyncSession, create_actor
):
    """A second agent claiming an already assigned ticket should receive 409 Conflict."""
    customer, _ = await create_actor("cust_dup_claim@example.com", role="customer")
    agent1, _ = await create_actor("agent_first@example.com", role="agent")
    _, headers_agent2 = await create_actor("agent_second@example.com", role="agent")

    ticket = Ticket(
        title="Already Claimed Ticket",
        description="Agent 1 already owns this ticket.",
        status="IN_PROGRESS",
        customer_id=customer.id,
        assigned_agent_id=agent1.id,
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    res = await client.post(
        f"/api/v1/tickets/{ticket.id}/assign",
        headers=headers_agent2,
    )
    assert res.status_code == 409

    # Verify that the original assignment remains unchanged
    await db_session.refresh(ticket)
    assert ticket.assigned_agent_id == agent1.id


async def test_customer_forbidden_from_claiming_ticket(
    client, db_session: AsyncSession, create_actor
):
    """A customer token should receive 403 Forbidden when accessing the ticket assignment endpoint."""
    customer, cust_headers = await create_actor(
        "cust_no_assign@example.com", role="customer"
    )

    ticket = Ticket(
        title="Customer Claim Attempt",
        description="Customer cannot assign tickets.",
        status="OPEN",
        customer_id=customer.id,
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    res = await client.post(
        f"/api/v1/tickets/{ticket.id}/assign",
        headers=cust_headers,
    )
    assert res.status_code == 403


async def test_agent_with_four_active_tickets_claims_fifth(
    client, db_session: AsyncSession, create_actor
):
    """
    An agent with four active tickets should be able to claim a fifth ticket.
    PROCESSED tickets should not count toward the active ticket limit.
    """
    customer, _ = await create_actor("cust_quota4@example.com", role="customer")
    agent, agent_headers = await create_actor("agent_quota4@example.com", role="agent")

    # Four active (IN_PROGRESS) tickets plus one PROCESSED ticket, which should not count toward the active limit
    existing_tickets = [
        Ticket(
            title=f"Active Ticket {i}",
            description="In progress work.",
            status="IN_PROGRESS",
            customer_id=customer.id,
            assigned_agent_id=agent.id,
        )
        for i in range(4)
    ]
    existing_tickets.append(
        Ticket(
            title="Completed Work Ticket",
            description="Already processed, waiting admin review.",
            status="PROCESSED",
            customer_id=customer.id,
            assigned_agent_id=agent.id,
        )
    )
    fifth_open_ticket = Ticket(
        title="Fifth Open Ticket",
        description="Should succeed as 5th active ticket.",
        status="OPEN",
        customer_id=customer.id,
    )
    db_session.add_all([*existing_tickets, fifth_open_ticket])
    await db_session.commit()
    await db_session.refresh(fifth_open_ticket)

    res = await client.post(
        f"/api/v1/tickets/{fifth_open_ticket.id}/assign",
        headers=agent_headers,
    )
    assert res.status_code == 200
    assert res.json()["assigned_agent_id"] == str(agent.id)


async def test_agent_at_five_active_tickets_blocked_from_sixth(
    client, db_session: AsyncSession, create_actor
):
    """Claiming a sixth ticket should return 400 when the agent has five active tickets (IN_PROGRESS + REOPENED)."""
    customer, _ = await create_actor("cust_quota5@example.com", role="customer")
    agent, agent_headers = await create_actor("agent_quota5@example.com", role="agent")

    # Four IN_PROGRESS tickets plus one REOPENED ticket equals five active tickets
    active_tickets = [
        Ticket(
            title=f"Active {i}",
            description="Active ticket.",
            status="IN_PROGRESS",
            customer_id=customer.id,
            assigned_agent_id=agent.id,
        )
        for i in range(4)
    ]
    active_tickets.append(
        Ticket(
            title="Reopened Active Ticket",
            description="Counts as active.",
            status="REOPENED",
            customer_id=customer.id,
            assigned_agent_id=agent.id,
        )
    )
    sixth_open_ticket = Ticket(
        title="Sixth Open Ticket",
        description="Must be blocked by 5-ticket limit.",
        status="OPEN",
        customer_id=customer.id,
    )
    db_session.add_all([*active_tickets, sixth_open_ticket])
    await db_session.commit()
    await db_session.refresh(sixth_open_ticket)

    res = await client.post(
        f"/api/v1/tickets/{sixth_open_ticket.id}/assign",
        headers=agent_headers,
    )
    assert res.status_code == 400
    assert "limit (5) reached" in res.json()["detail"].lower()


async def test_concurrent_claims_by_two_agents_only_one_wins(
    client, db_session: AsyncSession, create_actor
):
    """
    Concurrency race test: When two agents claim the same ticket simultaneously,
    exactly one should receive 200 OK and the other 409 Conflict.
    """
    customer, _ = await create_actor("cust_race@example.com", role="customer")
    agent_1, headers_1 = await create_actor("racer1@example.com", role="agent")
    agent_2, headers_2 = await create_actor("racer2@example.com", role="agent")

    ticket = Ticket(
        title="High Demand Ticket",
        description="Two agents racing to claim this ticket.",
        status="OPEN",
        customer_id=customer.id,
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    # Send both claim requests concurrently
    res_1, res_2 = await asyncio.gather(
        client.post(f"/api/v1/tickets/{ticket.id}/assign", headers=headers_1),
        client.post(f"/api/v1/tickets/{ticket.id}/assign", headers=headers_2),
    )

    status_codes = sorted([res_1.status_code, res_2.status_code])
    assert status_codes == [200, 409]

    # Verify that the database persisted exactly one winner
    winner_query = select(Ticket).where(Ticket.id == ticket.id)
    final_ticket = (await db_session.execute(winner_query)).scalar_one()
    await db_session.refresh(final_ticket)
    assert final_ticket.assigned_agent_id in (agent_1.id, agent_2.id)
    assert final_ticket.status == "IN_PROGRESS"
