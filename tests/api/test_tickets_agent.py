from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.models.ticket_model import Ticket


async def test_agent_views_unassigned_open_pool(
    client, db_session: AsyncSession, create_actor
):
    """The pool should contain only unassigned OPEN tickets, not assigned or closed tickets."""
    customer, _ = await create_actor("cust_pool@example.com", role="customer")
    agent, agent_headers = await create_actor("agent_pool@example.com", role="agent")

    open_ticket = Ticket(
        title="Open Pool Ticket",
        description="Needs an agent to pick up.",
        priority="MEDIUM",
        status="OPEN",
        customer_id=customer.id,
    )
    assigned_ticket = Ticket(
        title="Already Taken Ticket",
        description="Already being worked on.",
        priority="HIGH",
        status="IN_PROGRESS",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    closed_ticket = Ticket(
        title="Closed Historical Ticket",
        description="Already closed by admin.",
        priority="LOW",
        status="CLOSED",
        customer_id=customer.id,
    )
    db_session.add_all([open_ticket, assigned_ticket, closed_ticket])
    await db_session.commit()

    res = await client.get("/api/v1/tickets/pool", headers=agent_headers)
    assert res.status_code == 200
    pool = res.json()
    assert len(pool) == 1
    assert pool[0]["title"] == "Open Pool Ticket"
    assert pool[0]["status"] == "OPEN"


async def test_customer_forbidden_from_agent_pool(client, create_actor):
    """A customer token should receive 403 Forbidden when accessing the agent pool route."""
    _, cust_headers = await create_actor("cust_no_pool@example.com", role="customer")

    res = await client.get("/api/v1/tickets/pool", headers=cust_headers)
    assert res.status_code == 403


async def test_agent_views_only_own_assigned_tickets(
    client, db_session: AsyncSession, create_actor
):
    """Agent A should see only their own tickets, not Agent B's, at GET /tickets/assigned."""
    customer, _ = await create_actor("cust_queue@example.com", role="customer")
    agent_a, headers_a = await create_actor("agent_a@example.com", role="agent")
    agent_b, _ = await create_actor("agent_b@example.com", role="agent")

    ticket_a = Ticket(
        title="Agent A Task",
        description="Assigned to Agent A.",
        status="IN_PROGRESS",
        customer_id=customer.id,
        assigned_agent_id=agent_a.id,
    )
    ticket_b = Ticket(
        title="Agent B Task",
        description="Assigned to Agent B.",
        status="IN_PROGRESS",
        customer_id=customer.id,
        assigned_agent_id=agent_b.id,
    )
    db_session.add_all([ticket_a, ticket_b])
    await db_session.commit()

    res = await client.get("/api/v1/tickets/assigned", headers=headers_a)
    assert res.status_code == 200
    items = res.json()
    assert len(items) == 1
    assert items[0]["title"] == "Agent A Task"


async def test_claimed_ticket_disappears_from_pool(client, create_actor):
    """A claimed ticket should disappear from the unassigned pool."""
    _, cust_headers = await create_actor("cust_disappear@example.com", role="customer")
    _, agent_headers = await create_actor("agent_disappear@example.com", role="agent")

    create_res = await client.post(
        "/api/v1/tickets/",
        data={
            "title": "Pool Disappear Check",
            "description": "Testing pool removal on claim.",
        },
        headers=cust_headers,
    )
    ticket_id = create_res.json()["id"]

    # Claim the ticket
    claim_res = await client.post(
        f"/api/v1/tickets/{ticket_id}/assign", headers=agent_headers
    )
    assert claim_res.status_code == 200

    # The pool should now be empty
    pool_res = await client.get("/api/v1/tickets/pool", headers=agent_headers)
    assert pool_res.status_code == 200
    assert pool_res.json() == []
