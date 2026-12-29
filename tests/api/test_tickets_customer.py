from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.models.ticket_model import Ticket


async def test_create_ticket_success_with_optional_image(
    client, db_session: AsyncSession, create_actor, valid_image_bytes: bytes
):
    """An authenticated customer can create a ticket with valid data and an optional screenshot."""
    customer, headers = await create_actor(
        "cust_a@example.com", role="customer", name="Rahul"
    )

    res = await client.post(
        "/api/v1/tickets/",
        data={
            "title": "Payment deducted twice",
            "description": "UPI payment debited twice for order #9921.",
            "priority": "HIGH",
        },
        files=[("problem_images", ("screenshot.png", valid_image_bytes, "image/png"))],
        headers=headers,
    )

    assert res.status_code == 201
    data = res.json()
    assert data["title"] == "Payment deducted twice"
    assert data["priority"] == "HIGH"
    assert data["status"] == "OPEN"
    assert data["ticket_number"] >= 1001
    assert data["assigned_agent_name"] is None
    assert len(data["problem_image_urls"]) == 1

    # Verify database persistence and JWT-enforced ownership
    query = select(Ticket).where(Ticket.id == data["id"])
    saved_ticket = (await db_session.execute(query)).scalar_one()
    assert saved_ticket.customer_id == customer.id
    assert saved_ticket.problem_images is not None
    assert len(saved_ticket.problem_images) == 1
    assert saved_ticket.problem_images[0].endswith(".webp")


async def test_create_ticket_with_empty_problem_image_placeholder(
    client, create_actor
):
    """An empty text placeholder for the optional image field is ignored."""
    _, headers = await create_actor("cust_no_image@example.com", role="customer")

    res = await client.post(
        "/api/v1/tickets/",
        data={
            "title": "Missing screenshot",
            "description": "The issue details do not include a screenshot.",
            "priority": "MEDIUM",
        },
        files=[("problem_images", (None, ""))],
        headers=headers,
    )

    assert res.status_code == 201
    assert res.json()["problem_image_urls"] == []


async def test_create_ticket_without_token_rejected(client):
    """A ticket should not be created without an authentication header."""
    res = await client.post(
        "/api/v1/tickets/",
        data={
            "title": "Unauthenticated issue",
            "description": "Trying to raise ticket without login.",
        },
    )
    assert res.status_code in (401, 403)


async def test_agent_forbidden_from_creating_ticket(client, create_actor):
    """An agent should receive 403 Forbidden for the customer-only ticket creation route."""
    _, agent_headers = await create_actor("agent_try@example.com", role="agent")

    res = await client.post(
        "/api/v1/tickets/",
        data={
            "title": "Agent creating ticket",
            "description": "Agent should not be allowed to raise customer tickets.",
        },
        headers=agent_headers,
    )
    assert res.status_code == 403


async def test_create_ticket_invalid_priority_rejected(client, create_actor):
    """An invalid priority enum value should produce a 422 Validation Error"""
    _, headers = await create_actor("val_cust@example.com", role="customer")

    res = await client.post(
        "/api/v1/tickets/",
        data={
            "title": "Invalid priority test",
            "description": "Testing invalid priority enum value.",
            "priority": "EXTREME_CRITICAL",  # Invalid enum value
        },
        headers=headers,
    )
    assert res.status_code == 422


async def test_customer_lists_only_own_tickets(client, create_actor):
    """A customer should see only their own tickets through GET /tickets/my."""
    _, headers_a = await create_actor("alice@example.com", role="customer")
    _, headers_b = await create_actor("bob@example.com", role="customer")

    # Alice creates one ticket
    await client.post(
        "/api/v1/tickets/",
        data={
            "title": "Alice Issue",
            "description": "Alice detailed problem description.",
        },
        headers=headers_a,
    )
    # Bob creates one ticket
    await client.post(
        "/api/v1/tickets/",
        data={"title": "Bob Issue", "description": "Bob detailed problem description."},
        headers=headers_b,
    )

    res_alice = await client.get("/api/v1/tickets/my", headers=headers_a)
    assert res_alice.status_code == 200
    tickets = res_alice.json()
    assert len(tickets) == 1
    assert tickets[0]["title"] == "Alice Issue"


async def test_customer_cannot_access_other_customer_ticket(client, create_actor):
    """IDOR security test: Customer B cannot access Customer A's ticket details and receives 404."""
    _, headers_a = await create_actor("owner_a@example.com", role="customer")
    _, headers_b = await create_actor("intruder_b@example.com", role="customer")

    create_res = await client.post(
        "/api/v1/tickets/",
        data={
            "title": "Private Ticket A",
            "description": "Sensitive order details inside.",
        },
        headers=headers_a,
    )
    assert create_res.status_code == 201
    ticket_a_id = create_res.json()["id"]

    # Customer B tries to fetch Customer A's ticket by ID
    res_b = await client.get(f"/api/v1/tickets/my/{ticket_a_id}", headers=headers_b)
    assert res_b.status_code == 404
    assert res_b.json()["detail"] == "Ticket not found"
