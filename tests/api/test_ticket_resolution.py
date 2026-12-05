from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.core.config import settings
from customer_support_management_api.models.ticket_model import Ticket
from customer_support_management_api.services.storage_service import (
    internal_minio_client,
)


async def test_assigned_agent_resolves_ticket_with_real_minio_upload(
    client, db_session: AsyncSession, create_actor, valid_image_bytes: bytes
):
    """Resolving with a valid proof image should save a .webp file to MinIO and set the status to PROCESSED."""
    customer, _ = await create_actor("cust_res@example.com", role="customer")
    agent, agent_headers = await create_actor("agent_res@example.com", role="agent")

    ticket = Ticket(
        title="Order Stuck in Pending",
        description="Payment done but order not confirmed.",
        status="IN_PROGRESS",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    res = await client.post(
        f"/api/v1/tickets/{ticket.id}/resolve",
        data={
            "resolution_note": "Verified payment gateway logs and confirmed the order manually."
        },
        files=[("resolution_images", ("proof1.png", valid_image_bytes, "image/png"))],
        headers=agent_headers,
    )

    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "PROCESSED"
    assert data["resolved_at"] is not None
    assert len(data["resolution_image_urls"]) == 1

    # Verify the database record and the real MinIO object
    updated = (
        await db_session.execute(select(Ticket).where(Ticket.id == ticket.id))
    ).scalar_one()
    await db_session.refresh(updated)
    assert updated.resolution_images is not None
    assert len(updated.resolution_images) == 1
    stored_key = updated.resolution_images[0]
    assert stored_key.endswith(".webp")

    stat = internal_minio_client.stat_object(
        settings.STORAGE_TEST_BUCKET_NAME, stored_key
    )
    assert stat.size is not None
    assert stat.size > 0
    assert stat.content_type == "image/webp"


async def test_resolve_with_two_proof_images_stores_both(
    client, db_session: AsyncSession, create_actor, valid_image_bytes: bytes
):
    """Uploading two proof images should store both in MinIO and include links to them."""
    customer, _ = await create_actor("cust_multi@example.com", role="customer")
    agent, agent_headers = await create_actor("agent_multi@example.com", role="agent")

    ticket = Ticket(
        title="Double Proof Ticket",
        description="Needs before and after screenshots.",
        status="IN_PROGRESS",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    res = await client.post(
        f"/api/v1/tickets/{ticket.id}/resolve",
        data={
            "resolution_note": "Attached both gateway refund receipt and updated order screenshot."
        },
        files=[
            ("resolution_images", ("before.png", valid_image_bytes, "image/png")),
            ("resolution_images", ("after.png", valid_image_bytes, "image/png")),
        ],
        headers=agent_headers,
    )

    assert res.status_code == 200
    assert len(res.json()["resolution_image_urls"]) == 2


async def test_different_agent_forbidden_from_resolving_ticket(
    client, db_session: AsyncSession, create_actor, valid_image_bytes: bytes
):
    """Security test: Agent B cannot resolve a ticket assigned to Agent A and should receive 403."""
    customer, _ = await create_actor("cust_owner_ag@example.com", role="customer")
    agent_a, _ = await create_actor("agent_owner@example.com", role="agent")
    _, headers_agent_b = await create_actor("agent_intruder@example.com", role="agent")

    ticket = Ticket(
        title="Agent A Exclusive Ticket",
        description="Assigned strictly to Agent A.",
        status="IN_PROGRESS",
        customer_id=customer.id,
        assigned_agent_id=agent_a.id,
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    res = await client.post(
        f"/api/v1/tickets/{ticket.id}/resolve",
        data={"resolution_note": "Trying to hijack another agent's resolution."},
        files=[("resolution_images", ("proof.png", valid_image_bytes, "image/png"))],
        headers=headers_agent_b,
    )
    assert res.status_code == 403


async def test_customer_forbidden_from_resolving_ticket(
    client, db_session: AsyncSession, create_actor, valid_image_bytes: bytes
):
    """A customer token should receive 403 Forbidden when accessing the /resolve endpoint."""
    customer, cust_headers = await create_actor(
        "cust_no_res@example.com", role="customer"
    )
    agent, _ = await create_actor("agent_assigned@example.com", role="agent")

    ticket = Ticket(
        title="Customer Resolve Block",
        description="Customers cannot mark tickets processed.",
        status="IN_PROGRESS",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    res = await client.post(
        f"/api/v1/tickets/{ticket.id}/resolve",
        data={"resolution_note": "Customer trying to self-resolve."},
        files=[("resolution_images", ("proof.png", valid_image_bytes, "image/png"))],
        headers=cust_headers,
    )
    assert res.status_code == 403


async def test_resolve_without_proof_image_rejected(
    client, db_session: AsyncSession, create_actor
):
    """A resolution without the required proof image should be rejected."""
    customer, _ = await create_actor("cust_no_img@example.com", role="customer")
    agent, agent_headers = await create_actor("agent_no_img@example.com", role="agent")

    ticket = Ticket(
        title="Missing Proof Test",
        description="Agent submits text without image.",
        status="IN_PROGRESS",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    res = await client.post(
        f"/api/v1/tickets/{ticket.id}/resolve",
        data={"resolution_note": "Resolved without attaching any screenshot proof."},
        headers=agent_headers,
    )
    assert res.status_code in (400, 422)


async def test_resolve_rejects_spoofed_corrupt_image(
    client, db_session: AsyncSession, create_actor
):
    """Pillow should reject corrupt or text bytes labeled with the spoofed image/png MIME type."""
    customer, _ = await create_actor("cust_spoof@example.com", role="customer")
    agent, agent_headers = await create_actor("agent_spoof@example.com", role="agent")

    ticket = Ticket(
        title="Spoofed File Test",
        description="Uploading fake PNG bytes.",
        status="IN_PROGRESS",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    fake_png_bytes = b"This is plain text disguised as a PNG file"
    res = await client.post(
        f"/api/v1/tickets/{ticket.id}/resolve",
        data={"resolution_note": "Uploading fake file to bypass validation."},
        files=[("resolution_images", ("fake.png", fake_png_bytes, "image/png"))],
        headers=agent_headers,
    )
    assert res.status_code == 400
    assert "not a valid image" in res.json()["detail"].lower()


async def test_minio_cleanup_when_db_commit_fails(
    client,
    db_session: AsyncSession,
    create_actor,
    valid_image_bytes: bytes,
    monkeypatch,
):
    """If the database commit fails after a MinIO upload, the uploaded MinIO object should be deleted."""
    customer, _ = await create_actor("cust_rollback@example.com", role="customer")
    agent, agent_headers = await create_actor(
        "agent_rollback@example.com", role="agent"
    )

    ticket = Ticket(
        title="Rollback Cleanup Test",
        description="Simulating DB failure after MinIO upload.",
        status="IN_PROGRESS",
        customer_id=customer.id,
        assigned_agent_id=agent.id,
    )
    db_session.add(ticket)
    await db_session.commit()
    await db_session.refresh(ticket)

    # Force AsyncSession.commit to fail during the resolve endpoint call
    async def broken_commit(self):
        raise RuntimeError("Simulated PostgreSQL commit failure")

    monkeypatch.setattr(AsyncSession, "commit", broken_commit)

    try:
        await client.post(
            f"/api/v1/tickets/{ticket.id}/resolve",
            data={
                "resolution_note": "Testing rollback cleanup of uploaded MinIO proof."
            },
            files=[
                ("resolution_images", ("proof.png", valid_image_bytes, "image/png"))
            ],
            headers=agent_headers,
        )
    except RuntimeError:
        pass

    # Verify that no orphaned objects remain in the MinIO test bucket
    remaining_objects = list(
        internal_minio_client.list_objects(
            settings.STORAGE_TEST_BUCKET_NAME, recursive=True
        )
    )
    assert remaining_objects == []
