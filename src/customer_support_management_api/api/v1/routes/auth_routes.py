from fastapi import APIRouter, BackgroundTasks, Depends, status

from customer_support_management_api.core.security import create_access_token
from customer_support_management_api.services.email_service import send_otp_email

router = APIRouter()
from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.core.database import get_db
from customer_support_management_api.schemas.auth_schema import (
    CustomerRegisterRequest,
    CustomerRegisterResponse,
    UserPublicResponse,
    VerifyEmailRequest,
    VerifyEmailResponse,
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
    Register a customer by validating input, hashing the password, and generating
    a secure six-digit OTP.

    The pending registration is saved to the `email_verifications` staging table,
    and an OTP email is queued for delivery.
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
    response_model=VerifyEmailResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify OTP and complete registration (Returns JWT Access Token)",
)
async def verify_email(
    verify_in: VerifyEmailRequest,
    db: AsyncSession = Depends(get_db),  # noqa: B008
):
    """
    Verify the OTP, remove the staging record, create the user, and return a JWT
    for dashboard access.
    """
    # Verify the email and create the user while cleaning up the staging record.
    user = await auth_service.verify_customer_email(db=db, verify_in=verify_in)

    # Generate a JWT for the newly verified user.
    token_payload = {
        "sub": str(user.id),
        "role": user.role,
        "email": user.email,
    }
    access_token = create_access_token(data=token_payload)

    # Return the user details and access token.
    return VerifyEmailResponse(
        message="Email verified successfully. Welcome to Support Desk!",
        access_token=access_token,
        token_type="bearer",
        user=UserPublicResponse(
            id=str(user.id),
            email=user.email,
            name=user.name,
            role=user.role,
            email_verified=user.email_verified,
        ),
    )
