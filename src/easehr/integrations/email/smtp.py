import smtplib
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from urllib.parse import urlencode, urlsplit, urlunsplit

from anyio import CapacityLimiter, to_thread

from easehr.integrations.email.config import LocalEmailSettings
from easehr.modules.authentication.email_verification import VerificationMail

_LIMIT = CapacityLimiter(2)


def build_verification_message(
    settings: LocalEmailSettings,
    mail: VerificationMail,
) -> EmailMessage:
    """Build a plain-text local verification email without logging its token."""

    query = urlencode({"token": mail.token.get_secret_value()})
    verification_url = urlunsplit(
        urlsplit(str(settings.verification_url))._replace(query=query)
    )

    message = EmailMessage()
    message["Subject"] = "Verify your EaseHR email"
    message["From"] = str(settings.mail_from)
    message["To"] = mail.recipient
    message["Date"] = format_datetime(datetime.now(UTC), usegmt=True)
    message["Message-ID"] = make_msgid("easehr", "example.com")

    message.set_content(
        "Hello,\n\n"
        "Use the link below to verify your EaseHR email address:\n\n"
        f"{verification_url}\n\n"
        "This verification link expires in 30 minutes.\n\n"
        "If you did not request this email, you can ignore it.\n"
    )

    return message


class LocalSmtpTransport:
    """Send email through a loopback SMTP capture service such as Mailpit."""

    def __init__(self, settings: LocalEmailSettings) -> None:
        self._settings = settings

    async def __call__(self, mail: VerificationMail) -> None:
        """Provide the async sender interface used by delivery services."""

        message = build_verification_message(self._settings, mail)

        await to_thread.run_sync(
            self._send,
            message,
            limiter=_LIMIT,
        )

    def _send(self, message: EmailMessage) -> None:
        with smtplib.SMTP(
            host=self._settings.smtp_host,
            port=self._settings.smtp_port,
            timeout=self._settings.smtp_timeout,
        ) as client:
            client.send_message(message)
