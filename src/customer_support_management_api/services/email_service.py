import smtplib
from email.message import EmailMessage

from customer_support_management_api.core.config import settings


def send_otp_email(recipient_email: str, otp: str, user_name: str) -> None:
    """
    Sends the customer a plain-text verification code email via SMTP.
    """
    msg = EmailMessage()
    msg["Subject"] = "Your Verification Code - Support Desk"
    msg["From"] = settings.MAIL_FROM
    msg["To"] = recipient_email

    # Plain-text content only
    content = (
        f"Hello {user_name},\n\n"
        f"Your verification code is: {otp}\n\n"
        f"This code will expire in 10 minutes.\n"
        f"If you did not request this, please ignore this email.\n\n"
        f"— Support Desk Team"
    )
    msg.set_content(content)

    # Send the email through the Mailpit SMTP port
    with smtplib.SMTP(settings.MAIL_SERVER, settings.MAIL_PORT) as server:
        server.send_message(msg)
