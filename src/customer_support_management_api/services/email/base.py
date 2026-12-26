from abc import ABC, abstractmethod


class EmailProvider(ABC):
    """Contract for all email delivery providers (SMTP/Mailpit, Brevo, etc.)."""

    @abstractmethod
    def send_email(
        self,
        to_email: str,
        to_name: str,
        subject: str,
        body: str,
        html_body: str | None = None,
    ) -> None:
        """Deliver a single email message to the recipient."""