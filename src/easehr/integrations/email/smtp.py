import smtplib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from urllib.parse import urlencode, urlsplit, urlunsplit
from uuid import UUID

from anyio import CapacityLimiter, to_thread
from email_validator import EmailNotValidError, validate_email
from pydantic import SecretStr

from easehr.integrations.email.config import LocalEmailSettings
from easehr.integrations.email.templates import (
    account_html,
    verification_html,
    verification_text,
)
from easehr.modules.authentication.email_verification import VerificationMail

_LIMIT = CapacityLimiter(2)


def build_verification_message(
    settings: LocalEmailSettings,
    mail: VerificationMail,
) -> EmailMessage:
    """Build a multipart local verification email without logging its token."""

    try:
        address = validate_email(mail.recipient, check_deliverability=False)
    except EmailNotValidError:
        raise ValueError("Expected a single verification recipient") from None

    fragment = urlencode({"token": mail.token.get_secret_value()})
    verification_url = urlunsplit(
        urlsplit(str(settings.verification_url))._replace(fragment=fragment)
    )

    message = EmailMessage()
    message["Subject"] = "Verify your EaseHive HR email"
    message["From"] = str(settings.mail_from)
    message["To"] = Address(username=address.local_part, domain=address.domain)
    message["Date"] = format_datetime(datetime.now(UTC), usegmt=True)
    message["Message-ID"] = make_msgid("easehr", "example.com")

    message.set_content(verification_text(verification_url))
    message.add_alternative(verification_html(verification_url), subtype="html")

    return message


class LocalSmtpTransport:
    """Send email through a loopback SMTP capture service such as Mailpit."""

    def __init__(
        self,
        settings: LocalEmailSettings,
        *,
        account_sender: Callable[[str, str, str, str], Awaitable[None]] | None = None,
    ) -> None:
        self._account_sender = account_sender
        self._settings = settings

    async def __call__(self, mail: VerificationMail) -> None:
        """Provide the async sender interface used by delivery services."""

        message = build_verification_message(self._settings, mail)

        await to_thread.run_sync(
            self._send,
            message,
            limiter=_LIMIT,
        )

    async def notify_mfa(
        self, recipient: str, event: str, case_id: UUID | None = None
    ) -> None:
        action = {
            "assisted_requested": "HR recorded an in-person identity check for your device recovery.",
            "assisted_waiting": "Security confirmed a callback. Sign-in is blocked. Contact security immediately to dispute this during the 24-hour hold.",
            "assisted_release": "HR is supervising your replacement key setup. Never give anyone your password.",
            "assisted_complete": "Your replacement authenticator is ready. Sign in again.",
            "enrollment_started": "Authenticator setup started.",
            "replacement_started": "Authenticator replacement started.",
            "recovery_started": "A recovery code was used. The old authenticator was blocked and all browsers signed out.",
            "codes_replaced": "Your recovery codes were replaced. Contact security immediately if you did not do this.",
            "activated": "A new authenticator was activated.",
        }[event]
        if case_id:
            action += f"\nRecovery case ID: {case_id}\nUse the local recovery page to stop an unexpected request. Never send anyone your password."
        await self._alert(recipient, action)

    async def onboard(
        self, recipient: str, action: str, code: SecretStr, details: dict
    ) -> None:
        if action == "signup":
            message = "Create your local EaseHive HR account. Only enter this code yourself on the signup page within 15 minutes. This cannot reset an existing account."
        elif action == "register" and details.get("personal"):
            message = f"Use this code within 30 minutes to create {details['name']} with your personal email. This does not verify a company domain. Never share the code."
        elif action == "register":
            message = f"Only if you authorise {details['applicant']} as the first Root Owner of {details['name']}, give that person this company code through a trusted channel within 30 minutes."
        else:
            message = f"You have an invitation from {details['name']} ({details['domain']}) for the role {details['role']}. Confirm the company and sender independently. Open http://localhost:8765/#invite on the computer running EaseHive HR. Use this email address and enter your invitation code yourself within 24 hours."
        await self._alert(
            recipient, message + "\n\n" + code.get_secret_value(), kind=action
        )

    async def notify_security(self, recipient: str, reason: str, stage: str) -> None:
        if stage == "escalated":
            message = "A company security incident has been escalated. Contact the security team immediately."
        elif reason.startswith("ownership_") and reason != "ownership_denied":
            message = "A company ownership decision needs review."
        elif reason.startswith("recovery_"):
            message = "A company recovery case needs review."
        else:
            message = {
                "different_browser": "Another browser family signed in while a session was active.",
                "login_after_failures": "A sign-in succeeded after repeated failed checks.",
                "repeated_failures": "Several sign-in or verification checks failed.",
                "ownership_denied": "An ownership request from your account was denied.",
            }.get(reason, "New security activity was recorded.")
        await self._alert(
            recipient,
            message
            + " Open EaseHive HR directly and check Security activity. Never share your password or codes.",
        )

    async def notify_ownership(
        self, recipient: str, company: UUID, result: dict
    ) -> None:
        description = {
            "standby": "An emergency succession plan was registered.",
            "planned": "A planned Root Owner transfer was proposed.",
            "review": "HR has requested emergency succession.",
            "holding": "Security has confirmed the request. The objection period has started.",
            "cancelled": "The succession plan was stopped.",
            "complete": "The nominated administrator accepted the Root Owner role.",
            "suspended": "An administrator membership was suspended.",
        }[result["state"]]
        body = f"{description}\nCompany ID: {company}"
        if "plan_id" in result:
            body += f"\nPlan ID: {result['plan_id']}\nSuccessor membership ID: {result['nominee']}\nUse the local ownership page to stop an unexpected pending plan."
        if result["state"] in ("planned", "standby", "holding"):
            body += f"\nEarliest next step: {result['ready_at']}"
        if result["state"] in ("planned", "standby", "holding", "review"):
            body += f"\nExpires: {result['expires_at']}"
        await self._alert(recipient, body)

    async def candidate_code(self, recipient: str, code: SecretStr) -> None:
        await self._alert(
            recipient,
            "Enter this code only on your EaseHive HR job application within 15 minutes. Never share it.\n\n"
            + code.get_secret_value()
            + "\n",
            candidate=True,
        )

    async def _alert(
        self, recipient: str, action: str, *, candidate=False, kind="security"
    ) -> None:
        address = validate_email(recipient, check_deliverability=False)
        subject = "EaseHive HR " + (
            "application code"
            if candidate
            else {
                "signup": "signup code",
                "register": "company registration code",
                "approve": "company invitation",
                "security": "account security alert",
            }[kind]
        )
        body = action + (
            "\nIgnore this email if you did not request a code."
            if candidate or kind == "signup"
            else "\nIf this was unexpected, contact your administrator immediately."
        )
        html = account_html(subject, body, invitation=kind == "approve")
        if self._account_sender and not candidate:
            await self._account_sender(address.normalized, subject, body, html)
            return
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = str(self._settings.mail_from)
        message["To"] = Address(username=address.local_part, domain=address.domain)
        message["Date"] = format_datetime(datetime.now(UTC), usegmt=True)
        message["Message-ID"] = make_msgid("easehr", "example.com")
        message.set_content(body)
        if not candidate:
            message.add_alternative(html, subtype="html")
        await to_thread.run_sync(self._send, message, limiter=_LIMIT)

    async def interview(
        self, recipient: str, invitation: str, *, notice: str | None = None
    ) -> str:
        address = validate_email(recipient, check_deliverability=False)
        if address.domain not in {"example.com", "example.org", "example.net"}:
            raise ValueError("Practice recipient required")
        message = EmailMessage()
        label = {
            None: "invitation",
            "confirmation": "confirmed",
            "alternatives": "new times requested",
            "cancellation": "cancelled",
            "reminder": "reminder",
        }[notice]
        message["Subject"] = f"EaseHive HR practice interview {label}"
        message["From"] = str(self._settings.mail_from)
        message["To"] = Address(username=address.local_part, domain=address.domain)
        message["Date"] = format_datetime(datetime.now(UTC), usegmt=True)
        message["Message-ID"] = make_msgid("easehr", "example.com")
        message.set_content(invitation)
        return await to_thread.run_sync(
            self._interview_attempt, message, limiter=_LIMIT
        )

    def _interview_attempt(self, message: EmailMessage) -> str:
        try:
            client = smtplib.SMTP(
                host=self._settings.smtp_host,
                port=self._settings.smtp_port,
                timeout=self._settings.smtp_timeout,
            )
        except OSError:
            return "failed"
        try:
            client.send_message(message)
            return "accepted"
        except (
            smtplib.SMTPRecipientsRefused,
            smtplib.SMTPSenderRefused,
            smtplib.SMTPHeloError,
        ):
            return "failed"
        except smtplib.SMTPDataError as exc:
            return "failed" if 400 <= exc.smtp_code < 600 else "unknown"
        except OSError:
            return "unknown"
        finally:
            client.close()

    def _send(self, message: EmailMessage) -> None:
        with smtplib.SMTP(
            host=self._settings.smtp_host,
            port=self._settings.smtp_port,
            timeout=self._settings.smtp_timeout,
        ) as client:
            client.send_message(message)
