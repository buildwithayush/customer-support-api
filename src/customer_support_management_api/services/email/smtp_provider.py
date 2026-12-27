import smtplib
from email.message import EmailMessage

from customer_support_management_api.core.config import settings
from customer_support_management_api.services.email.base import EmailProvider


class SmtpEmailProvider(EmailProvider):
    """Local/Dev/Load-Test email delivery using SMTP (e.g. Mailpit)."""

    def send_email(
        self,
        to_email: str,
        to_name: str,
        subject: str,
        body: str,
        html_body: str | None = None,
    ) -> None:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = f"{settings.EMAIL_FROM_NAME} <{settings.MAIL_FROM}>"
        msg["To"] = f"{to_name} <{to_email}>" if to_name else to_email

        msg.set_content(body)
        if html_body:
            msg.add_alternative(html_body, subtype="html")

        try:
            with smtplib.SMTP(
                settings.MAIL_SERVER, settings.MAIL_PORT, timeout=10
            ) as server:
                server.send_message(msg)
        except Exception as err:
            print(f"[Email:SMTP] Failed to send email to {to_email}: {err}")
            raise
