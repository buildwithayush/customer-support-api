from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy import select

from customer_support_management_api.api.v1.deps import get_current_user, require_roles
from customer_support_management_api.core.security import (
    create_access_token,
    verify_password,
)
from customer_support_management_api.models.user_model import User
from customer_support_management_api.services.email_service import send_otp_email

router = APIRouter()
from sqlalchemy.ext.asyncio import AsyncSession

from customer_support_management_api.core.database import get_db
from customer_support_management_api.core.rate_limiter import limiter
from customer_support_management_api.schemas.auth_schema import (
    AgentAcceptInviteRequest,
    AgentInviteRequest,
    AgentStatusResponse,
    CustomerLoginRequest,
    CustomerRegisterRequest,
    CustomerRegisterResponse,
    DeleteAccountConfirmRequest,
    DeleteAccountResponse,
    ForgotPasswordRequest,
    GenericMessageResponse,
    ResetPasswordRequest,
    TokenResponse,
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
@limiter.limit("5/minute")
async def register_customer(
    request: Request,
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
@limiter.limit("10/minute")
async def verify_email(
    request: Request,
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


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Login with email and password to get JWT",
)
@limiter.limit("10/minute")
async def login(
    request: Request,
    login_in: CustomerLoginRequest,
    db: AsyncSession = Depends(get_db),  # noqa: B008
):
    """Verify the email and password, then return a new JWT."""
    query = select(User).where(User.email == login_in.email)
    user = (await db.execute(query)).scalar_one_or_none()

    # The user does not exist or the password is incorrect.
    if not user or not verify_password(login_in.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    # Check whether the user's email has been verified.
    if not user.email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email before logging in",
        )

    # JWT generation
    token_payload = {
        "sub": str(user.id),
        "role": user.role,
        "email": user.email,
    }
    token = create_access_token(data=token_payload)

    return TokenResponse(access_token=token, token_type="bearer")


@router.get(
    "/me",
    response_model=UserPublicResponse,
    status_code=status.HTTP_200_OK,
    summary="Get current logged-in user profile (Protected)",
)
async def get_my_profile(
    current_user: User = Depends(get_current_user),  # noqa: B008
):
    """Return the profile for requests with a valid JWT."""
    return UserPublicResponse(
        id=str(current_user.id),
        email=current_user.email,
        name=current_user.name,
        role=current_user.role,
        email_verified=current_user.email_verified,
    )


@router.get(
    "/agent-dashboard",
    response_model=UserPublicResponse,
    status_code=status.HTTP_200_OK,
    summary="Get current logged-in agent profile (Protected)",
)
async def agent_dashboard(
    current_agent: User = Depends(require_roles("agent")),  # noqa: B008
):
    """Sirf role='agent' wale users hi is endpoint ko access kar sakte hain."""
    return UserPublicResponse(
        id=str(current_agent.id),
        email=current_agent.email,
        name=current_agent.name,
        role=current_agent.role,
        email_verified=current_agent.email_verified,
    )


@router.get(
    "/admin-dashboard",
    response_model=UserPublicResponse,
    status_code=status.HTTP_200_OK,
    summary="Admin only super-protected dashboard (RBAC)",
)
async def admin_dashboard(
    current_admin: User = Depends(require_roles("admin")),  # noqa: B008
):
    """Sirf role='admin' wale users hi is endpoint ko access kar sakte hain."""
    return UserPublicResponse(
        id=str(current_admin.id),
        email=current_admin.email,
        name=current_admin.name,
        role=current_admin.role,
        email_verified=current_admin.email_verified,
    )


@router.post(
    "/admin/agents/invite",
    response_model=GenericMessageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Invite a new support agent via email OTP (Admin Only)",
)
async def invite_support_agent(
    invite_in: AgentInviteRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),  # noqa: B008
    current_admin: User = Depends(require_roles("admin")),  # noqa: B008
):
    staging, plain_otp = await auth_service.invite_agent_staging(db, invite_in)
    background_tasks.add_task(
        send_otp_email,
        recipient_email=staging.email,
        otp=plain_otp,
        user_name=staging.name,
        purpose="AGENT_INVITE",
    )
    return GenericMessageResponse(message=f"Agent invitation sent to {staging.email}.")

@router.post(
    "/agents/accept-invite",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Verify invite OTP and set password to activate agent account",
)
async def accept_agent_invitation(
    accept_in: AgentAcceptInviteRequest,
    db: AsyncSession = Depends(get_db),  # noqa: B008
):
    return await auth_service.accept_agent_invite(db, accept_in)

@router.post(
    "/forgot-password",
    response_model=GenericMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Request a 6-digit password reset OTP",
)
@limiter.limit("5/minute")
async def forgot_password(
    request: Request,
    forgot_in: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),  # noqa: B008
):
    user, plain_otp = await auth_service.request_password_reset(db, forgot_in)
    if user and plain_otp:
        background_tasks.add_task(
            send_otp_email,
            recipient_email=user.email,
            otp=plain_otp,
            user_name=user.name,
            purpose="RESET_PASSWORD",
        )
    return GenericMessageResponse(
        message="If an active account exists with that email, a password reset OTP has been sent."
    )

@router.post(
    "/reset-password",
    response_model=GenericMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify OTP and set a new password",
)
@limiter.limit("5/minute")
async def reset_password(
    request: Request,
    reset_in: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),  # noqa: B008
):
    await auth_service.reset_user_password(db, reset_in)
    return GenericMessageResponse(
        message="Password has been reset successfully. You can now log in."
    )

@router.patch(
    "/admin/agents/{agent_id}/deactivate",
    response_model=AgentStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Deactivate a support agent and release their active tickets (Admin Only)",
)
async def deactivate_agent(
    agent_id: UUID,
    db: AsyncSession = Depends(get_db),  # noqa: B008
    current_admin: User = Depends(require_roles("admin")),  # noqa: B008
):
    return await auth_service.deactivate_agent_account(db, agent_id)

@router.post(
    "/me/delete-request",
    response_model=DeleteAccountResponse,
    status_code=status.HTTP_200_OK,
    summary="Request OTP to delete the logged-in user's account",
)
@limiter.limit("5/minute")
async def request_delete_my_account(
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),  # noqa: B008
    current_user: User = Depends(get_current_user),  # noqa: B008
):
    return await auth_service.request_account_deletion(
        db=db,
        current_user=current_user,
        background_tasks=background_tasks,
    )

@router.delete(
    "/me",
    response_model=DeleteAccountResponse,
    status_code=status.HTTP_200_OK,
    summary="Confirm OTP and soft-delete/anonymize the logged-in user's account",
)
@limiter.limit("5/minute")
async def delete_my_account(
    request: Request,
    payload: DeleteAccountConfirmRequest,
    db: AsyncSession = Depends(get_db),  # noqa: B008
    current_user: User = Depends(get_current_user),  # noqa: B008
):
    return await auth_service.confirm_account_deletion(
        db=db,
        current_user=current_user,
        otp=payload.otp,
    )