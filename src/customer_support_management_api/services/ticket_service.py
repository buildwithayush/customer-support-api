from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from customer_support_management_api.models.ticket_model import Ticket
from customer_support_management_api.models.user_model import User
from customer_support_management_api.schemas.ticket_schema import (
    AdminReviewDecision,
    AdminTicketResponse,
    AdminTicketReviewRequest,
    AgentTicketResponse,
    CustomerTicketResponse,
    TicketCreateForm,
    TicketPriority,
    TicketResolveForm,
    TicketStatus,
)
from customer_support_management_api.services.storage_service import (
    delete_ticket_images,
    get_presigned_image_urls,
    upload_ticket_images,
)

MAX_ACTIVE_TICKETS_PER_AGENT = 5


# ==========================================
# 1. TIME & RESPONSE MAPPING HELPERS
# ==========================================


def _compute_days_open(created_at: datetime) -> int:
    now = datetime.now(UTC)
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    return max(0, (now - created_at).days)


def _format_time_since(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    now = datetime.now(UTC)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    delta = now - dt
    total_seconds = int(delta.total_seconds())
    if total_seconds < 60:
        return "Just now"
    minutes = total_seconds // 60
    if minutes < 60:
        return f"{minutes} min{'s' if minutes > 1 else ''} ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} hour{'s' if hours > 1 else ''} ago"
    days = hours // 24
    return f"{days} day{'s' if days > 1 else ''} ago"


def _to_customer_response(
    ticket: Ticket, bucket_name: str | None = None
) -> CustomerTicketResponse:
    return CustomerTicketResponse(
        id=ticket.id,
        ticket_number=ticket.ticket_number,
        title=ticket.title,
        description=ticket.description,
        priority=TicketPriority(ticket.priority),
        status=TicketStatus(ticket.status),
        problem_image_urls=get_presigned_image_urls(ticket.problem_images, bucket_name),
        assigned_agent_name=ticket.assigned_agent.name
        if ticket.assigned_agent
        else None,
        assigned_at=ticket.assigned_at,
        assigned_since=_format_time_since(ticket.assigned_at),
        resolution_note=ticket.resolution_note,
        resolution_image_urls=get_presigned_image_urls(
            ticket.resolution_images, bucket_name
        ),
        days_open=_compute_days_open(ticket.created_at),
        created_at=ticket.created_at,
        resolved_at=ticket.resolved_at,
        closed_at=ticket.closed_at,
    )


def _to_agent_response(
    ticket: Ticket, bucket_name: str | None = None
) -> AgentTicketResponse:
    return AgentTicketResponse(
        id=ticket.id,
        ticket_number=ticket.ticket_number,
        title=ticket.title,
        description=ticket.description,
        priority=TicketPriority(ticket.priority),
        status=TicketStatus(ticket.status),
        problem_image_urls=get_presigned_image_urls(ticket.problem_images, bucket_name),
        customer_name=ticket.customer.name,
        assigned_agent_id=ticket.assigned_agent_id,
        assigned_at=ticket.assigned_at,
        assigned_since=_format_time_since(ticket.assigned_at),
        resolution_note=ticket.resolution_note,
        resolution_image_urls=get_presigned_image_urls(
            ticket.resolution_images, bucket_name
        ),
        admin_review_note=ticket.admin_review_note,
        days_open=_compute_days_open(ticket.created_at),
        created_at=ticket.created_at,
        resolved_at=ticket.resolved_at,
    )


def _to_admin_response(
    ticket: Ticket, bucket_name: str | None = None
) -> AdminTicketResponse:
    return AdminTicketResponse(
        id=ticket.id,
        ticket_number=ticket.ticket_number,
        title=ticket.title,
        description=ticket.description,
        priority=TicketPriority(ticket.priority),
        status=TicketStatus(ticket.status),
        problem_image_urls=get_presigned_image_urls(ticket.problem_images, bucket_name),
        customer_id=ticket.customer_id,
        customer_name=ticket.customer.name,
        customer_email=ticket.customer.email,
        assigned_agent_id=ticket.assigned_agent_id,
        assigned_agent_name=ticket.assigned_agent.name
        if ticket.assigned_agent
        else None,
        assigned_agent_email=ticket.assigned_agent.email
        if ticket.assigned_agent
        else None,
        resolution_note=ticket.resolution_note,
        resolution_image_urls=get_presigned_image_urls(
            ticket.resolution_images, bucket_name
        ),
        closed_by_admin_id=ticket.closed_by_admin_id,
        closed_by_admin_name=ticket.closed_by_admin.name
        if ticket.closed_by_admin
        else None,
        admin_review_note=ticket.admin_review_note,
        days_open=_compute_days_open(ticket.created_at),
        created_at=ticket.created_at,
        assigned_at=ticket.assigned_at,
        resolved_at=ticket.resolved_at,
        closed_at=ticket.closed_at,
    )


def _customer_ticket_query():
    return select(Ticket).options(
        joinedload(Ticket.assigned_agent),
    )


def _agent_ticket_query():
    return select(Ticket).options(
        joinedload(Ticket.customer),
    )


def _admin_ticket_query():
    return select(Ticket).options(
        joinedload(Ticket.customer),
        joinedload(Ticket.assigned_agent),
        joinedload(Ticket.closed_by_admin),
    )


# ==========================================
# 2. CUSTOMER OPERATIONS
# ==========================================


async def create_customer_ticket(
    db: AsyncSession,
    customer: User,
    form_data: TicketCreateForm,
    problem_files: list[UploadFile] | None = None,
    bucket_name: str | None = None,
) -> CustomerTicketResponse:
    new_ticket = Ticket(
        title=form_data.title,
        description=form_data.description,
        priority=form_data.priority.value,
        status=TicketStatus.OPEN.value,
        customer_id=customer.id,
    )
    db.add(new_ticket)
    await db.flush()  # Generate the ticket UUID for use in the upload folder path

    uploaded_paths: list[str] = []
    try:
        if problem_files:
            uploaded_paths = await upload_ticket_images(
                files=problem_files,
                folder_prefix=f"tickets/{new_ticket.id}/customer",
                bucket_name=bucket_name,
            )
            new_ticket.problem_images = uploaded_paths

        await db.commit()
    except Exception:
        await db.rollback()
        if uploaded_paths:
            await delete_ticket_images(uploaded_paths, bucket_name=bucket_name)
        raise

    query = _customer_ticket_query().where(Ticket.id == new_ticket.id)
    saved_ticket = (await db.execute(query)).unique().scalar_one()
    return _to_customer_response(saved_ticket, bucket_name)


async def get_customer_tickets(
    db: AsyncSession,
    customer_id: UUID,
    skip: int = 0,
    limit: int = 20,
    bucket_name: str | None = None,
) -> list[CustomerTicketResponse]:
    query = (
        _customer_ticket_query()
        .where(Ticket.customer_id == customer_id)
        .order_by(Ticket.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    tickets = (await db.execute(query)).unique().scalars().all()
    return [_to_customer_response(t, bucket_name) for t in tickets]


async def get_customer_ticket_detail(
    db: AsyncSession,
    ticket_id: UUID,
    customer_id: UUID,
    bucket_name: str | None = None,
) -> CustomerTicketResponse:
    query = _customer_ticket_query().where(
        Ticket.id == ticket_id,
        Ticket.customer_id == customer_id,
    )
    ticket = (await db.execute(query)).unique().scalar_one_or_none()
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found",
        )
    return _to_customer_response(ticket, bucket_name)


# ==========================================
# 3. AGENT OPERATIONS
# ==========================================


async def get_unassigned_ticket_pool(
    db: AsyncSession,
    skip: int = 0,
    limit: int = 20,
    bucket_name: str | None = None,
) -> list[AgentTicketResponse]:
    """Show only tickets that have not been assigned to any agent."""
    query = (
        _agent_ticket_query()
        .where(
            Ticket.assigned_agent_id.is_(None),
            Ticket.status == TicketStatus.OPEN.value,
        )
        .order_by(Ticket.created_at.asc())
        .offset(skip)
        .limit(limit)
    )
    tickets = (await db.execute(query)).unique().scalars().all()
    return [_to_agent_response(t, bucket_name) for t in tickets]


async def get_agent_assigned_tickets(
    db: AsyncSession,
    agent_id: UUID,
    skip: int = 0,
    limit: int = 20,
    bucket_name: str | None = None,
) -> list[AgentTicketResponse]:
    """Get the agent's assigned tickets (IN_PROGRESS, REOPENED, or PROCESSED)."""
    query = (
        _agent_ticket_query()
        .where(Ticket.assigned_agent_id == agent_id)
        .order_by(Ticket.assigned_at.desc())
        .offset(skip)
        .limit(limit)
    )
    tickets = (await db.execute(query)).unique().scalars().all()
    return [_to_agent_response(t, bucket_name) for t in tickets]


async def assign_ticket_to_agent(
    db: AsyncSession,
    ticket_id: UUID,
    agent: User,
    bucket_name: str | None = None,
) -> AgentTicketResponse:
    # 1. Hoarding prevention: check the agent's current active ticket count
    active_count_query = select(func.count(Ticket.id)).where(
        Ticket.assigned_agent_id == agent.id,
        Ticket.status.in_(
            [TicketStatus.IN_PROGRESS.value, TicketStatus.REOPENED.value]
        ),
    )
    active_count = (await db.execute(active_count_query)).scalar_one()

    if active_count >= MAX_ACTIVE_TICKETS_PER_AGENT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Active ticket limit ({MAX_ACTIVE_TICKETS_PER_AGENT}) reached. Resolve existing tickets first.",
        )

    # 2. Use a row-level lock (`with_for_update`) to prevent concurrent double-claim races
    lock_query = select(Ticket).where(Ticket.id == ticket_id).with_for_update()
    ticket = (await db.execute(lock_query)).scalar_one_or_none()

    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found"
        )

    if ticket.assigned_agent_id is not None or ticket.status != TicketStatus.OPEN.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ticket is already assigned or not available in the open pool.",
        )

    ticket.assigned_agent_id = agent.id
    ticket.status = TicketStatus.IN_PROGRESS.value
    ticket.assigned_at = datetime.now(UTC)

    await db.commit()

    refreshed_query = _agent_ticket_query().where(Ticket.id == ticket.id)
    updated_ticket = (await db.execute(refreshed_query)).unique().scalar_one()
    return _to_agent_response(updated_ticket, bucket_name)


async def resolve_ticket_by_agent(
    db: AsyncSession,
    ticket_id: UUID,
    agent: User,
    resolve_form: TicketResolveForm,
    resolution_files: list[UploadFile],
    bucket_name: str | None = None,
) -> AgentTicketResponse:
    # 1. Mandatory proof image check
    if not resolution_files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least 1 resolution proof image is required to mark ticket as processed.",
        )

    query = select(Ticket).where(Ticket.id == ticket_id)
    ticket = (await db.execute(query)).scalar_one_or_none()

    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found"
        )

    if ticket.assigned_agent_id != agent.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only resolve tickets assigned to you.",
        )

    if ticket.status not in (
        TicketStatus.IN_PROGRESS.value,
        TicketStatus.REOPENED.value,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot resolve ticket from '{ticket.status}' state.",
        )

    old_resolution_images = (
        list(ticket.resolution_images) if ticket.resolution_images else []
    )
    uploaded_paths: list[str] = []

    try:
        uploaded_paths = await upload_ticket_images(
            files=resolution_files,
            folder_prefix=f"tickets/{ticket.id}/agent",
            bucket_name=bucket_name,
        )
        ticket.resolution_note = resolve_form.resolution_note
        ticket.resolution_images = uploaded_paths
        ticket.status = TicketStatus.PROCESSED.value
        ticket.resolved_at = datetime.now(UTC)

        await db.commit()
    except Exception:
        await db.rollback()
        if uploaded_paths:
            await delete_ticket_images(uploaded_paths, bucket_name=bucket_name)
        raise

    # Clean up the old proof images if a REOPENED ticket is resolved again
    if old_resolution_images:
        await delete_ticket_images(old_resolution_images, bucket_name=bucket_name)

    refreshed_query = _agent_ticket_query().where(Ticket.id == ticket.id)
    updated_ticket = (await db.execute(refreshed_query)).unique().scalar_one()
    return _to_agent_response(updated_ticket, bucket_name)


# ==========================================
# 4. ADMIN OPERATIONS
# ==========================================


async def get_all_tickets_for_admin(
    db: AsyncSession,
    status_filter: TicketStatus | None = None,
    skip: int = 0,
    limit: int = 20,
    bucket_name: str | None = None,
) -> list[AdminTicketResponse]:
    """Allow the admin to view all tickets, agents, and proof images."""
    query = _admin_ticket_query()
    if status_filter:
        query = query.where(Ticket.status == status_filter.value)

    query = query.order_by(Ticket.created_at.desc()).offset(skip).limit(limit)
    tickets = (await db.execute(query)).unique().scalars().all()
    return [_to_admin_response(t, bucket_name) for t in tickets]


async def get_closed_tickets_for_admin(
    db: AsyncSession,
    skip: int = 0,
    limit: int = 20,
    bucket_name: str | None = None,
) -> list[AdminTicketResponse]:
    """Return only CLOSED tickets in ascending order by `closed_at`."""
    query = (
        _admin_ticket_query()
        .where(Ticket.status == TicketStatus.CLOSED.value)
        .order_by(Ticket.closed_at.asc())
        .offset(skip)
        .limit(limit)
    )
    tickets = (await db.execute(query)).unique().scalars().all()
    return [_to_admin_response(t, bucket_name) for t in tickets]


async def review_processed_ticket_by_admin(
    db: AsyncSession,
    ticket_id: UUID,
    admin: User,
    review_in: AdminTicketReviewRequest,
    bucket_name: str | None = None,
) -> AdminTicketResponse:
    """Allow an admin to verify a PROCESSED ticket and mark it CLOSED or REOPENED."""
    query = select(Ticket).where(Ticket.id == ticket_id)
    ticket = (await db.execute(query)).scalar_one_or_none()

    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found"
        )

    if ticket.status != TicketStatus.PROCESSED.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only tickets in 'PROCESSED' state can be reviewed by Admin.",
        )

    ticket.admin_review_note = review_in.review_note

    if review_in.decision == AdminReviewDecision.APPROVE:
        ticket.status = TicketStatus.CLOSED.value
        ticket.closed_by_admin_id = admin.id
        ticket.closed_at = datetime.now(UTC)
    else:
        # Reject: reopen the ticket so the agent can continue working
        ticket.status = TicketStatus.REOPENED.value

    await db.commit()

    refreshed_query = _admin_ticket_query().where(Ticket.id == ticket.id)
    updated_ticket = (await db.execute(refreshed_query)).unique().scalar_one()
    return _to_admin_response(updated_ticket, bucket_name)
