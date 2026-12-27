import httpx

from customer_support_management_api.core.config import settings
from customer_support_management_api.services.email.base import EmailProvider


class BrevoEmailProvider(EmailProvider):
    """Production email delivery using Brevo v3 HTTP API."""

    def __init__(self) -> None:
        if not settings.BREVO_API_KEY:
            raise ValueError("BREVO_API_KEY must be set when EMAIL_PROVIDER='brevo'.")
        if not settings.MAIL_FROM:
            raise ValueError(
                "MAIL_FROM (verified Brevo sender email) must be set when EMAIL_PROVIDER='brevo'."
            )

        self.headers = {
            "api-key": settings.BREVO_API_KEY,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def send_email(
        self,
        to_email: str,
        to_name: str,
        subject: str,
        body: str,
        html_body: str | None = None,
    ) -> None:
        payload: dict = {
            "sender": {
                "name": settings.EMAIL_FROM_NAME,
                "email": settings.MAIL_FROM,
            },
            "to": [
                {
                    "email": to_email,
                    "name": to_name or to_email,
                }
            ],
            "subject": subject,
            "textContent": body,
        }

        if html_body:
            payload["htmlContent"] = html_body

        with httpx.Client(timeout=10.0) as client:
            res = client.post(
                settings.BREVO_API_URL, json=payload, headers=self.headers
            )

        if res.status_code not in (200, 201, 202):
            raise RuntimeError(
                f"[Email:Brevo] Failed to send email to {to_email}: "
                f"{res.status_code} - {res.text}"
            )
