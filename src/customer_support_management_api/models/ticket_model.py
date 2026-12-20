from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Sequence,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from customer_support_management_api.core.database import Base

if TYPE_CHECKING:
    from customer_support_management_api.models.user_model import User

# Human-readable sequential ticket number (#1001, #1002, ...)
ticket_number_seq = Sequence("ticket_number_seq", start=1001, increment=1)


class Ticket(Base):
    __tablename__ = "tickets"

    __table_args__ = (
        CheckConstraint(
            "priority IN ('LOW', 'MEDIUM', 'HIGH', 'URGENT')",
            name="tickets_priority_check",
        ),
        CheckConstraint(
            "status IN ('OPEN', 'IN_PROGRESS', 'PROCESSED', 'CLOSED', 'REOPENED')",
            name="tickets_status_check",
        ),
        Index("ix_tickets_pool", "status", "assigned_agent_id", "created_at"),
        Index("ix_tickets_agent_queue", "assigned_agent_id", "assigned_at"),
        Index("ix_tickets_customer_created", "customer_id", "created_at"),
    )

    # 1. Identity
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    ticket_number: Mapped[int] = mapped_column(
        Integer,
        ticket_number_seq,
        server_default=ticket_number_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # 2. Customer Issue Details
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="MEDIUM"
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="OPEN", index=True
    )
    problem_images: Mapped[list[str] | None] = mapped_column(
        ARRAY(String(512)), nullable=True
    )

    # 3. Ownership & Accountability (Foreign Keys -> users.id)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    assigned_agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # 4. Agent Resolution Proof
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolution_images: Mapped[list[str] | None] = mapped_column(
        ARRAY(String(512)), nullable=True
    )

    # 5. Admin Verification & Closure Audit
    closed_by_admin_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    admin_review_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    # 6. Lifecycle & SLA Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )
    assigned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
        onupdate=datetime.now,
    )

    # 7. Explicit Relationships (disambiguated via foreign_keys)
    customer: Mapped[User] = relationship(
        "User",
        foreign_keys=[customer_id],
        back_populates="created_tickets",
    )
    assigned_agent: Mapped[User | None] = relationship(
        "User",
        foreign_keys=[assigned_agent_id],
        back_populates="assigned_tickets",
    )
    closed_by_admin: Mapped[User | None] = relationship(
        "User",
        foreign_keys=[closed_by_admin_id],
        back_populates="closed_tickets",
    )
