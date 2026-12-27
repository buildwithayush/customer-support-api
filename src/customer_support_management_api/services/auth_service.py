import asyncio
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import BackgroundTasks, HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.core.config import settings
from customer_support_management_api.core.security import (
    create_access_token,
    generate_otp,
    hash_otp,
    hash_password,
)
from customer_support_management_api.models.ticket_model import Ticket
from customer_support_management_api.models.user_model import User
from customer_support_management_api.models.verification_model import EmailVerification
from customer_support_management_api.schemas.auth_schema import (
    AgentAcceptInviteRequest,
    AgentInviteRequest,
    AgentStatusResponse,
    CustomerRegisterRequest,
    ForgotPasswordRequest,
    ResetPasswordRequest,
    TokenResponse,
    VerifyEmailRequest,
)
from customer_support_management_api.services.email_service import send_otp_email


async def register_customer_staging(
    db: AsyncSession, register_in: CustomerRegisterRequest
) -> tuple[EmailVerification, str]:
    """
    Saves or updates the customer registration request in the staging table
    and returns the plain OTP for dispatch.
    """
    # 1. Check Whether the email of the user is already registered in the main users table
    user_query = select(User).where(User.email == register_in.email)
    existing_user = (await db.execute(user_query)).scalar_one_or_none()

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email is already registered",
        )

    # 1  Generate OTP, hash it, and set the expiration time
    plain_otp = generate_otp()

    # 2. Hash the password using Argon2id for secure storage
    # 3  Hash the Otp
    pwd_hash, otp_hashed = await asyncio.gather(
        asyncio.to_thread(hash_password, register_in.password),
        asyncio.to_thread(hash_otp, plain_otp),
    )
    expires_at = datetime.now(UTC) + timedelta(minutes=settings.OTP_EXPIRY_MINUTES)

    # 4. Check if the email already exists in the staging table and update or insert accordingly
    staging_query = select(EmailVerification).where(
        EmailVerification.email == register_in.email
    )
    staging_record = (await db.execute(staging_query)).scalar_one_or_none()

    if staging_record:
        # Update existing staging record
        staging_record.name = register_in.name
        staging_record.purpose = "REGISTER_CUSTOMER"
        staging_record.role = "customer"
        staging_record.password_hash = pwd_hash
        staging_record.otp_hash = otp_hashed
        staging_record.expires_at = expires_at
    else:
        # Create a new staging record
        staging_record = EmailVerification(
            email=register_in.email,
            name=register_in.name,
            purpose="REGISTER_CUSTOMER",
            role="customer",
            password_hash=pwd_hash,
            otp_hash=otp_hashed,
            expires_at=expires_at,
        )
        db.add(staging_record)

    # 5. Atomic commit
    await db.commit()
    await db.refresh(staging_record)

    # Return the plain OTP so the email service can send it to the customer
    return staging_record, plain_otp


async def verify_customer_email(
    db: AsyncSession,
    verify_in: VerifyEmailRequest,
) -> User:
    """
    1. Search for the record in the staging table.
    2. Verify the expiration time and OTP hash.
    3. Save the customer in the main `users` table.
    4. Delete the record from the staging table in an atomic transaction.
    """
    # 1. Fetch the staging record
    query = select(EmailVerification).where(
        EmailVerification.email == verify_in.email,
        EmailVerification.purpose == "REGISTER_CUSTOMER",
    )
    staging_record = (await db.execute(query)).scalar_one_or_none()

    if not staging_record:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No pending verification found for this email",
        )

    # 2. Check whether the OTP has expired
    current_time = datetime.now(UTC)
    if current_time > staging_record.expires_at:
        # Delete the expired record from the staging table
        await db.delete(staging_record)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP has expired. Please register again.",
        )

    # 3. Match the OTP by comparing hashes
    input_otp_hash = await asyncio.to_thread(hash_otp, verify_in.otp)
    if input_otp_hash != staging_record.otp_hash:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OTP",
        )

    # 4. Create a permanent user
    new_user = User(
        email=staging_record.email,
        name=staging_record.name,
        password_hash=staging_record.password_hash,
        role="customer",
        email_verified=True,
    )
    db.add(new_user)

    # 5. Delete the staging record
    await db.delete(staging_record)

    # 6. Commit both operations atomically
    await db.commit()
    await db.refresh(new_user)

    return new_user


# ==========================================
#  ADMIN INVITE AGENT & ACCEPT INVITE
# ==========================================


async def invite_agent_staging(
    db: AsyncSession,
    invite_in: AgentInviteRequest,
) -> tuple[EmailVerification, str]:
    """Stage an agent invitation and return the plain OTP for email delivery."""
    existing_user = (
        await db.execute(select(User).where(User.email == invite_in.email))
    ).scalar_one_or_none()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A user with this email already exists.",
        )

    plain_otp = generate_otp()

    otp_hash = await asyncio.to_thread(hash_otp, plain_otp)
    expires_at = datetime.now(UTC) + timedelta(minutes=settings.OTP_EXPIRY_MINUTES)

    staging = (
        await db.execute(
            select(EmailVerification).where(EmailVerification.email == invite_in.email)
        )
    ).scalar_one_or_none()

    if staging:
        staging.name = invite_in.name.strip()
        staging.purpose = "AGENT_INVITE"
        staging.role = "agent"
        staging.password_hash = ""
        staging.otp_hash = otp_hash
        staging.expires_at = expires_at
    else:
        staging = EmailVerification(
            email=invite_in.email,
            name=invite_in.name.strip(),
            purpose="AGENT_INVITE",
            role="agent",
            password_hash="",
            otp_hash=otp_hash,
            expires_at=expires_at,
        )
        db.add(staging)

    await db.commit()
    await db.refresh(staging)
    return staging, plain_otp


async def accept_agent_invite(
    db: AsyncSession,
    accept_in: AgentAcceptInviteRequest,
) -> TokenResponse:
    """Verify the agent invitation OTP and create an active agent account."""
    staging = (
        await db.execute(
            select(EmailVerification).where(
                EmailVerification.email == accept_in.email,
                EmailVerification.purpose == "AGENT_INVITE",
            )
        )
    ).scalar_one_or_none()

    if not staging:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid invite or no pending invitation found for this email.",
        )

    now = datetime.now(UTC)
    expires_at = (
        staging.expires_at.replace(tzinfo=UTC)
        if staging.expires_at.tzinfo is None
        else staging.expires_at
    )
    if now > expires_at:
        await db.delete(staging)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation code has expired. Please ask admin to re-invite.",
        )

    input_otp_hash = await asyncio.to_thread(hash_otp, accept_in.otp)
    if input_otp_hash != staging.otp_hash:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid verification code.",
        )

    new_agent = User(
        name=staging.name,
        email=staging.email,
        password_hash=await asyncio.to_thread(hash_password, accept_in.password),
        role="agent",
        email_verified=True,
        is_active=True,
    )
    db.add(new_agent)
    await db.delete(staging)
    await db.commit()
    await db.refresh(new_agent)

    access_token = create_access_token(
        data={
            "sub": str(new_agent.id),
            "role": new_agent.role,
            "email": new_agent.email,
        }
    )
    return TokenResponse(access_token=access_token)


# ==========================================
#  FORGOT & RESET PASSWORD
# ==========================================


async def request_password_reset(
    db: AsyncSession,
    forgot_in: ForgotPasswordRequest,
) -> tuple[User | None, str | None]:
    """
    Save a password-reset OTP for an active user.
    Return no user or OTP when the account is missing or inactive.
    """
    user = (
        await db.execute(select(User).where(User.email == forgot_in.email))
    ).scalar_one_or_none()

    if not user or not user.is_active:
        return None, None

    plain_otp = generate_otp()
    otp_hash = await asyncio.to_thread(hash_otp, plain_otp)
    expires_at = datetime.now(UTC) + timedelta(minutes=settings.OTP_EXPIRY_MINUTES)

    staging = (
        await db.execute(
            select(EmailVerification).where(EmailVerification.email == user.email)
        )
    ).scalar_one_or_none()

    if staging:
        staging.name = user.name
        staging.purpose = "RESET_PASSWORD"
        staging.role = "agent" if user.role == "agent" else "customer"
        staging.password_hash = ""
        staging.otp_hash = otp_hash
        staging.expires_at = expires_at
    else:
        staging = EmailVerification(
            email=user.email,
            name=user.name,
            purpose="RESET_PASSWORD",
            role="agent" if user.role == "agent" else "customer",
            password_hash="",
            otp_hash=otp_hash,
            expires_at=expires_at,
        )
        db.add(staging)

    await db.commit()
    return user, plain_otp


async def reset_user_password(
    db: AsyncSession,
    reset_in: ResetPasswordRequest,
) -> None:
    """Verify the reset OTP and update the user's password with Argon2id."""
    staging = (
        await db.execute(
            select(EmailVerification).where(
                EmailVerification.email == reset_in.email,
                EmailVerification.purpose == "RESET_PASSWORD",
            )
        )
    ).scalar_one_or_none()

    if not staging:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset request.",
        )

    now = datetime.now(UTC)
    expires_at = (
        staging.expires_at.replace(tzinfo=UTC)
        if staging.expires_at.tzinfo is None
        else staging.expires_at
    )
    if now > expires_at:
        await db.delete(staging)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password reset OTP has expired.",
        )

    input_otp_hash = await asyncio.to_thread(hash_otp, reset_in.otp)
    if input_otp_hash != staging.otp_hash:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OTP.",
        )

    user = (
        await db.execute(select(User).where(User.email == reset_in.email))
    ).scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active user account not found.",
        )

    user.password_hash = await asyncio.to_thread(hash_password, reset_in.new_password)
    await db.delete(staging)
    await db.commit()


# ==========================================
#  ADMIN DEACTIVATE AGENT & RELEASE TICKETS
# ==========================================


async def deactivate_agent_account(
    db: AsyncSession,
    agent_id: UUID,
) -> AgentStatusResponse:
    """Deactivate an agent and return active tickets to the open pool."""
    agent = (
        await db.execute(select(User).where(User.id == agent_id))
    ).scalar_one_or_none()

    if not agent or agent.role != "agent":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Support agent not found.",
        )

    if not agent.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Agent account is already deactivated.",
        )

    agent.is_active = False

    # Release active assigned tickets back to the open pool.
    release_stmt = (
        update(Ticket)
        .where(
            Ticket.assigned_agent_id == agent.id,
            Ticket.status.in_(["IN_PROGRESS", "REOPENED"]),
        )
        .values(
            status="OPEN",
            assigned_agent_id=None,
            assigned_at=None,
        )
    )
    result = await db.execute(release_stmt)
    released_count = getattr(result, "rowcount", 0) or 0

    await db.commit()
    await db.refresh(agent)

    return AgentStatusResponse(
        id=str(agent.id),
        name=agent.name,
        email=agent.email,
        role=agent.role,
        is_active=agent.is_active,
        released_tickets_count=released_count,
        message=f"Agent deactivated and {released_count} active ticket(s) returned to open pool.",
    )


async def request_account_deletion(
    db: AsyncSession,
    current_user: User,
    background_tasks: BackgroundTasks,
) -> dict:
    """Send a six-digit DELETE_ACCOUNT OTP to the logged-in user's email address."""
    otp = generate_otp()
    otp_hashed = hash_otp(otp)
    expires_at = datetime.now(UTC) + timedelta(minutes=10)

    existing = (
        await db.execute(
            select(EmailVerification).where(
                EmailVerification.email == current_user.email
            )
        )
    ).scalar_one_or_none()

    if existing:
        existing.name = current_user.name
        existing.purpose = "DELETE_ACCOUNT"
        existing.role = (
            current_user.role
            if current_user.role in ("customer", "agent")
            else "customer"
        )
        existing.password_hash = ""
        existing.otp_hash = otp_hashed
        existing.expires_at = expires_at
    else:
        db.add(
            EmailVerification(
                email=current_user.email,
                name=current_user.name,
                purpose="DELETE_ACCOUNT",
                role=current_user.role
                if current_user.role in ("customer", "agent")
                else "customer",
                password_hash="",
                otp_hash=otp_hashed,
                expires_at=expires_at,
            )
        )

    await db.commit()

    background_tasks.add_task(
        send_otp_email,
        recipient_email=current_user.email,
        otp=otp,
        user_name=current_user.name,
        purpose="DELETE_ACCOUNT",
    )

    return {"message": "Verification OTP sent to your registered email."}


async def confirm_account_deletion(
    db: AsyncSession,
    current_user: User,
    otp: str,
) -> dict:
    """
    Verify the OTP and atomically soft-delete and anonymize the user:
    - Set `is_active = False` to block existing JWTs.
    - Anonymize PII by replacing the email and name and randomizing the password.
    - Return an agent's active tickets to the OPEN pool.
    - Delete the `email_verifications` staging record.
    """
    record = (
        await db.execute(
            select(EmailVerification).where(
                EmailVerification.email == current_user.email,
                EmailVerification.purpose == "DELETE_ACCOUNT",
            )
        )
    ).scalar_one_or_none()

    if not record:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No pending account deletion request found.",
        )

    if datetime.now(UTC) > record.expires_at:
        await db.delete(record)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP has expired. Please request a new one.",
        )

    if hash_otp(otp) != record.otp_hash:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OTP.",
        )

    # Return the agent's active tickets to the pool when deleting their account.
    if current_user.role == "agent":
        await db.execute(
            update(Ticket)
            .where(
                Ticket.assigned_agent_id == current_user.id,
                Ticket.status.in_(("IN_PROGRESS", "REOPENED")),
            )
            .values(
                status="OPEN",
                assigned_agent_id=None,
                assigned_at=None,
            )
        )

    # Soft-delete and anonymize PII to preserve ticket history and foreign keys.
    current_user.is_active = False
    current_user.name = "Deleted User"
    current_user.email = f"deleted_{current_user.id}@deleted.local"
    current_user.password_hash = hash_password(secrets.token_urlsafe(32))

    # Consume staging OTP record
    await db.execute(delete(EmailVerification).where(EmailVerification.id == record.id))

    await db.commit()
    return {"message": "Your account has been permanently deleted."}
