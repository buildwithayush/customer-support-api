from collections.abc import Sequence
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from pydantic import WithJsonSchema
from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.api.v1.deps import require_roles
from customer_support_management_api.core.database import get_db
from customer_support_management_api.models.user_model import User
from customer_support_management_api.schemas.ticket_schema import (
    AdminTicketResponse,
    AdminTicketReviewRequest,
    AgentTicketResponse,
    CustomerTicketResponse,
    TicketCreateForm,
    TicketResolveForm,
    TicketStatus,
)
from customer_support_management_api.services import ticket_service

router = APIRouter()

ProblemImageUpload = Annotated[
    UploadFile | Literal[""],
    WithJsonSchema({"type": "string", "format": "binary"}),
]


def _clean_upload_files(
    files: Sequence[ProblemImageUpload] | None,
) -> list[UploadFile]:
    """Filter blank files received from Swagger UI or empty multipart inputs."""
    if not files:
        return []
    return [
        file
        for file in files
        if not isinstance(file, str) and file.filename and file.filename.strip()
    ]


# ==========================================
# 1. CUSTOMER ENDPOINTS
# ==========================================


@router.post(
    "/",
    response_model=CustomerTicketResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Raise a new support ticket (Customer)",
)
async def create_ticket(
    form_data: TicketCreateForm = Depends(TicketCreateForm.as_form),  # noqa: B008
    problem_images: list[ProblemImageUpload] = File(  # noqa: B008
        default=[],
        description="Optional problem screenshots (Max 2 images, JPEG/PNG/WEBP, max 5MB each)",
    ),
    db: AsyncSession = Depends(get_db),  # noqa: B008
    current_customer: User = Depends(require_roles("customer")),  # noqa: B008
):
    valid_files = _clean_upload_files(problem_images)
    return await ticket_service.create_customer_ticket(
        db=db,
        customer=current_customer,
        form_data=form_data,
        problem_files=valid_files,
    )


@router.get(
    "/my",
    response_model=list[CustomerTicketResponse],
    status_code=status.HTTP_200_OK,
    summary="List all tickets raised by the logged-in customer",
)
async def list_my_tickets(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),  # noqa: B008
    current_customer: User = Depends(require_roles("customer")),  # noqa: B008
):
    return await ticket_service.get_customer_tickets(
        db=db,
        customer_id=current_customer.id,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/my/{ticket_id}",
    response_model=CustomerTicketResponse,
    status_code=status.HTTP_200_OK,
    summary="Get details of a specific ticket raised by the customer",
)
async def get_my_ticket_detail(
    ticket_id: UUID,
    db: AsyncSession = Depends(get_db),  # noqa: B008
    current_customer: User = Depends(require_roles("customer")),  # noqa: B008
):
    return await ticket_service.get_customer_ticket_detail(
        db=db,
        ticket_id=ticket_id,
        customer_id=current_customer.id,
    )


# ==========================================
# 2. AGENT ENDPOINTS
# ==========================================


@router.get(
    "/pool",
    response_model=list[AgentTicketResponse],
    status_code=status.HTTP_200_OK,
    summary="View unassigned open tickets available to claim (Agent)",
)
async def view_unassigned_pool(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),  # noqa: B008
    current_agent: User = Depends(require_roles("agent")),  # noqa: B008
):
    return await ticket_service.get_unassigned_ticket_pool(
        db=db,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/assigned",
    response_model=list[AgentTicketResponse],
    status_code=status.HTTP_200_OK,
    summary="View tickets assigned to the logged-in agent",
)
async def view_my_assigned_tickets(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),  # noqa: B008
    current_agent: User = Depends(require_roles("agent")),  # noqa: B008
):
    return await ticket_service.get_agent_assigned_tickets(
        db=db,
        agent_id=current_agent.id,
        skip=skip,
        limit=limit,
    )


@router.post(
    "/{ticket_id}/assign",
    response_model=AgentTicketResponse,
    status_code=status.HTTP_200_OK,
    summary="Claim an unassigned ticket (Max 5 active tickets per agent)",
)
async def claim_ticket(
    ticket_id: UUID,
    db: AsyncSession = Depends(get_db),  # noqa: B008
    current_agent: User = Depends(require_roles("agent")),  # noqa: B008
):
    return await ticket_service.assign_ticket_to_agent(
        db=db,
        ticket_id=ticket_id,
        agent=current_agent,
    )


@router.post(
    "/{ticket_id}/resolve",
    response_model=AgentTicketResponse,
    status_code=status.HTTP_200_OK,
    summary="Submit resolution note & proof images to mark ticket PROCESSED",
)
async def resolve_ticket(
    ticket_id: UUID,
    resolve_form: TicketResolveForm = Depends(TicketResolveForm.as_form),  # noqa: B008
    resolution_images: list[UploadFile] = File(  # noqa: B008
        ...,
        description="Mandatory resolution proof screenshots (1 to 2 images, JPEG/PNG/WEBP, max 5MB each)",
    ),
    db: AsyncSession = Depends(get_db),  # noqa: B008
    current_agent: User = Depends(require_roles("agent")),  # noqa: B008
):
    valid_files = _clean_upload_files(resolution_images)
    return await ticket_service.resolve_ticket_by_agent(
        db=db,
        ticket_id=ticket_id,
        agent=current_agent,
        resolve_form=resolve_form,
        resolution_files=valid_files,
    )


# ==========================================
# 3. ADMIN ENDPOINTS
# ==========================================


@router.get(
    "/admin/all",
    response_model=list[AdminTicketResponse],
    status_code=status.HTTP_200_OK,
    summary="View all tickets across the system with optional status filter (Admin)",
)
async def admin_list_all_tickets(
    status_filter: TicketStatus | None = Query(default=None, alias="status"),  # noqa: B008
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),  # noqa: B008
    current_admin: User = Depends(require_roles("admin")),  # noqa: B008
):
    return await ticket_service.get_all_tickets_for_admin(
        db=db,
        status_filter=status_filter,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/admin/closed",
    response_model=list[AdminTicketResponse],
    status_code=status.HTTP_200_OK,
    summary="View closed tickets ordered by closed_at ascending (Admin)",
)
async def admin_list_closed_tickets(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),  # noqa: B008
    current_admin: User = Depends(require_roles("admin")),  # noqa: B008
):
    return await ticket_service.get_closed_tickets_for_admin(
        db=db,
        skip=skip,
        limit=limit,
    )


@router.post(
    "/admin/{ticket_id}/review",
    response_model=AdminTicketResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify resolution proof and APPROVE (CLOSED) or REJECT (REOPENED)",
)
async def admin_review_ticket(
    ticket_id: UUID,
    review_in: AdminTicketReviewRequest,
    db: AsyncSession = Depends(get_db),  # noqa: B008
    current_admin: User = Depends(require_roles("admin")),  # noqa: B008
):
    return await ticket_service.review_processed_ticket_by_admin(
        db=db,
        ticket_id=ticket_id,
        admin=current_admin,
        review_in=review_in,
    )
