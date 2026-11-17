import asyncio
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.core.config import settings
from customer_support_management_api.core.security import (
    generate_otp,
    hash_otp,
    hash_password,
)
from customer_support_management_api.models.user_model import User
from customer_support_management_api.models.verification_model import EmailVerification
from customer_support_management_api.schemas.auth_schema import (
    CustomerRegisterRequest,
    VerifyEmailRequest,
)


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
        asyncio.to_thread(hash_otp, plain_otp)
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
        staging_record.password_hash = pwd_hash
        staging_record.otp_hash = otp_hashed
        staging_record.expires_at = expires_at
    else:
        # Create a new staging record
        staging_record = EmailVerification(
            email=register_in.email,
            name=register_in.name,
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
    query = select(EmailVerification).where(EmailVerification.email == verify_in.email)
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
