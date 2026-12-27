import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from customer_support_management_api.core.database import Base


class EmailVerification(Base):
    __tablename__ = "email_verifications"

    __table_args__ = (
        CheckConstraint(
            "purpose IN ('REGISTER_CUSTOMER', 'AGENT_INVITE', 'RESET_PASSWORD','DELETE_ACCOUNT')",
            name="email_verifications_purpose_check",
        ),
        CheckConstraint(
            "role IN ('customer', 'agent')",
            name="email_verifications_role_check",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    purpose: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        server_default="REGISTER_CUSTOMER",
    )
    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default="customer",
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    otp_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
        onupdate=datetime.now,
    )
