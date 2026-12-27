from customer_support_management_api.core.config import settings
from customer_support_management_api.services.email.base import EmailProvider
from customer_support_management_api.services.email.smtp_provider import (
    SmtpEmailProvider,
)


def _build_email_provider() -> EmailProvider:
    """Create the configured email provider."""
    provider = settings.EMAIL_PROVIDER.strip().lower()

    if provider == "smtp":
        return SmtpEmailProvider()

    if provider == "brevo":
        from customer_support_management_api.services.email.brevo_provider import (
            BrevoEmailProvider,
        )

        return BrevoEmailProvider()

    raise ValueError(
        f"Unsupported EMAIL_PROVIDER '{settings.EMAIL_PROVIDER}'. "
        "Allowed values: 'smtp', 'brevo'."
    )


email_provider: EmailProvider = _build_email_provider()


def _build_otp_message(
    otp: str,
    user_name: str,
    purpose: str,
) -> tuple[str, str]:
    """Build the subject and plain-text body for an OTP email."""
    if purpose == "AGENT_INVITE":
        subject = "You're Invited to Join Support Desk as a Support Agent"
        body = (
            f"Hi {user_name},\n\n"
            "An administrator has invited you to join Support Desk as a Support Agent.\n"
            f"Your Onboarding Verification Code is: {otp}\n\n"
            "Use this code along with your email to set your password and activate your account.\n"
            "This code expires in 10 minutes.\n"
        )
        return subject, body

    if purpose == "RESET_PASSWORD":
        subject = "Support Desk - Password Reset OTP"
        body = (
            f"Hi {user_name},\n\n"
            "We received a request to reset your Support Desk password.\n"
            f"Your Password Reset OTP is: {otp}\n\n"
            "This code expires in 10 minutes. If you did not request this, ignore this email.\n"
        )
        return subject, body

    if purpose == "DELETE_ACCOUNT":
        subject = "Support Desk - Confirm Account Deletion"
        body = (
            f"Hi {user_name},\n\n"
            f"We received a request to permanently delete your Support Desk account.\n"
            f"Your Account Deletion OTP is: {otp}\n\n"
            f"This code expires in 10 minutes. If you did not request this, "
            f"please ignore this email and secure your account.\n"
        )
        return subject, body
    
    subject = "Welcome to Support Desk - Verify Your Email"
    body = (
        f"Hi {user_name},\n\n"
        f"Your Email Verification OTP is: {otp}\n\n"
        "This code expires in 10 minutes.\n"
    )
    return subject, body




def send_otp_email(
    recipient_email: str,
    otp: str,
    user_name: str,
    purpose: str = "REGISTER_CUSTOMER",
) -> None:
    """Send an OTP email through the configured provider."""
    subject, body = _build_otp_message(
        otp=otp,
        user_name=user_name,
        purpose=purpose,
    )

    email_provider.send_email(
        to_email=recipient_email,
        to_name=user_name,
        subject=subject,
        body=body,
    )
