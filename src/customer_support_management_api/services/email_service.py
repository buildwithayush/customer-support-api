import smtplib
from email.message import EmailMessage

from customer_support_management_api.core.config import settings


def send_otp_email(
    recipient_email: str,
    otp: str,
    user_name: str,
    purpose: str = "REGISTER_CUSTOMER",
) -> None:
    """Send an OTP email for registration, agent invitation, or password reset."""
    if purpose == "AGENT_INVITE":
        subject = "You're Invited to Join Support Desk as a Support Agent"
        body = (
            f"Hi {user_name},\n\n"
            "An administrator has invited you to join Support Desk as a Support Agent.\n"
            f"Your Onboarding Verification Code is: {otp}\n\n"
            "Use this code along with your email to set your password and activate your account.\n"
            "This code expires in 10 minutes.\n"
        )
    elif purpose == "RESET_PASSWORD":
        subject = "Support Desk - Password Reset OTP"
        body = (
            f"Hi {user_name},\n\n"
            "We received a request to reset your Support Desk password.\n"
            f"Your Password Reset OTP is: {otp}\n\n"
            "This code expires in 10 minutes. If you did not request this, ignore this email.\n"
        )
    else:
        subject = "Welcome to Support Desk - Verify Your Email"
        body = (
            f"Hi {user_name},\n\n"
            f"Your Email Verification OTP is: {otp}\n\n"
            "This code expires in 10 minutes.\n"
        )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.MAIL_FROM
    msg["To"] = recipient_email
    msg.set_content(body)

    with smtplib.SMTP(settings.MAIL_SERVER, settings.MAIL_PORT) as server:
        server.send_message(msg)
