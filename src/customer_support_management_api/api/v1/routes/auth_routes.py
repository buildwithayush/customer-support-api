from fastapi import APIRouter, BackgroundTasks, Depends, status

from customer_support_management_api.services.email_service import send_otp_email

router = APIRouter()
from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.core.database import get_db
from customer_support_management_api.schemas.auth_schema import (
    CustomerRegisterRequest,
    CustomerRegisterResponse,
    UserPublicResponse,
    VerifyEmailRequest,
)
from customer_support_management_api.services import auth_service


@router.post(
    "/register",
    response_model=CustomerRegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new customer (Pending Email Verification)",
)
async def register_customer(
    register_in: CustomerRegisterRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),  # noqa: B008
):
    """
    Customer registration endpoint:
    1. Validates input schema (email, name, password)
    2. Hashes password & creates secure 6-digit OTP
    3. Saves record to `email_verifications` staging table
    4. Returns confirmation message (OTP email dispatch hook)
    """
    staging_record, plain_otp = await auth_service.register_customer_staging(
        db=db, register_in=register_in
    )

    print(f"\n[DEV LOG] OTP for {staging_record.email}: {plain_otp}\n")

    background_tasks.add_task(
        send_otp_email,
        recipient_email=staging_record.email,
        otp=plain_otp,
        user_name=staging_record.name,
    )
    return CustomerRegisterResponse(
        message="Verification OTP sent to your email. Please verify to complete registration.",
        email=staging_record.email,
    )


@router.post(
    "/verify-email",
    response_model=UserPublicResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify OTP and complete customer registration",
)
async def verify_email(
    verify_in: VerifyEmailRequest,
    db: AsyncSession = Depends(get_db),  # noqa: B008
):
    """
    Verify the OTP, delete the record from the staging table,
    and permanently register the customer in the users table.
    """
    user = await auth_service.verify_customer_email(db=db, verify_in=verify_in)
    return UserPublicResponse(
        id=str(user.id),
        email=user.email,
        name=user.name,
        role=user.role,
        email_verified=user.email_verified,
    )