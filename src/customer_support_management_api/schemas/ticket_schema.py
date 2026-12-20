from datetime import datetime
from enum import Enum
from uuid import UUID

from fastapi import Form
from pydantic import BaseModel, Field, field_validator


class TicketPriority(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    URGENT = "URGENT"


class TicketStatus(str, Enum):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    PROCESSED = "PROCESSED"
    CLOSED = "CLOSED"
    REOPENED = "REOPENED"


class AdminReviewDecision(str, Enum):
    APPROVE = "APPROVE"  # Status -> CLOSED
    REJECT = "REJECT"  # Status -> REOPENED


# ==========================================
# 1. INPUT SCHEMAS (Requests)
# ==========================================


class TicketCreateForm(BaseModel):
    title: str = Field(..., min_length=5, max_length=255)
    description: str = Field(..., min_length=10, max_length=5000)
    priority: TicketPriority = Field(default=TicketPriority.MEDIUM)

    @field_validator("title", "description")
    @classmethod
    def strip_and_validate_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank or whitespace only.")
        return cleaned

    @classmethod
    def as_form(
        cls,
        title: str = Form(
            ...,
            min_length=5,
            max_length=255,
            examples=["Payment deducted but order failed"],
        ),
        description: str = Form(
            ...,
            min_length=10,
            max_length=5000,
            examples=["Amount debited via UPI, order status still pending."],
        ),
        priority: TicketPriority = Form(default=TicketPriority.MEDIUM),  # noqa: B008
    ) -> "TicketCreateForm":
        return cls(title=title, description=description, priority=priority)


class TicketResolveForm(BaseModel):
    resolution_note: str = Field(..., min_length=10, max_length=5000)

    @field_validator("resolution_note")
    @classmethod
    def validate_resolution_note(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Resolution note cannot be blank.")
        return cleaned

    @classmethod
    def as_form(
        cls,
        resolution_note: str = Form(
            ...,
            min_length=10,
            max_length=5000,
            examples=[
                "Verified payment gateway logs and manually confirmed the order."
            ],
        ),
    ) -> "TicketResolveForm":
        return cls(resolution_note=resolution_note)


class AdminTicketReviewRequest(BaseModel):
    decision: AdminReviewDecision
    review_note: str | None = Field(default=None, max_length=2000)

    @field_validator("review_note")
    @classmethod
    def clean_review_note(cls, value: str | None) -> str | None:
        if value is not None:
            cleaned = value.strip()
            return cleaned or None
        return None


# ==========================================
# 2. OUTPUT SCHEMAS (Role-Specific Views)
# ==========================================


class CustomerTicketResponse(BaseModel):
    """Customer view: hides the agent email and ID, showing only the agent name and assignment time."""

    id: UUID
    ticket_number: int
    title: str
    description: str
    priority: TicketPriority
    status: TicketStatus
    problem_image_urls: list[str] = []

    # Privacy-safe agent details
    assigned_agent_name: str | None = None
    assigned_at: datetime | None = None
    assigned_since: str | None = None

    # Agent resolution summary (visible once processed/closed)
    resolution_note: str | None = None
    resolution_image_urls: list[str] = []

    # Live computed age
    days_open: int
    created_at: datetime
    resolved_at: datetime | None = None
    closed_at: datetime | None = None


class AgentTicketResponse(BaseModel):
    """Agent pool & queue view."""

    id: UUID
    ticket_number: int
    title: str
    description: str
    priority: TicketPriority
    status: TicketStatus
    problem_image_urls: list[str] = []

    customer_name: str
    assigned_agent_id: UUID | None = None
    assigned_at: datetime | None = None
    assigned_since: str | None = None

    resolution_note: str | None = None
    resolution_image_urls: list[str] = []
    admin_review_note: str | None = None

    days_open: int
    created_at: datetime
    resolved_at: datetime | None = None


class AdminTicketResponse(BaseModel):
    """Admin full audit & review view."""

    id: UUID
    ticket_number: int
    title: str
    description: str
    priority: TicketPriority
    status: TicketStatus
    problem_image_urls: list[str] = []

    customer_id: UUID
    customer_name: str
    customer_email: str

    assigned_agent_id: UUID | None = None
    assigned_agent_name: str | None = None
    assigned_agent_email: str | None = None

    resolution_note: str | None = None
    resolution_image_urls: list[str] = []

    closed_by_admin_id: UUID | None = None
    closed_by_admin_name: str | None = None
    admin_review_note: str | None = None

    days_open: int
    created_at: datetime
    assigned_at: datetime | None = None
    resolved_at: datetime | None = None
    closed_at: datetime | None = None
