"""Explicit, bounded real-inbox testing for the local account service."""

import os
import re
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from email_validator import validate_email
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from easehr.integrations.email.config import LocalEmailSettings
from easehr.integrations.email.smtp import LocalSmtpTransport


class _Credentials(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env.resend", env_prefix="EASEHR_RESEND_", hide_input_in_errors=True
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls,
        init_settings,
        env_settings,
        dotenv_settings,
        file_secret_settings,
    ):
        # Shell variables must not silently expand the approved recipient list.
        return (dotenv_settings,)

    api_key: SecretStr
    recipients: SecretStr


class Resend:
    def __init__(self, config: _Credentials):
        self.key = config.api_key
        if not re.fullmatch(r"re_[A-Za-z0-9_-]{12,256}", self.key.get_secret_value()):
            raise ValueError("Invalid key")
        self.allowed = frozenset(
            validate_email(
                value.strip(), check_deliverability=False, allow_smtputf8=False
            ).normalized.lower()
            for value in config.recipients.get_secret_value().split(",")
        )
        if not 1 <= len(self.allowed) <= 5:
            raise ValueError("Expected one to five inboxes")
        self.remaining = 20

    async def __call__(
        self, recipient: str, subject: str, body: str, html: str
    ) -> None:
        # The account server runs one event loop. Reserve before the first await.
        if recipient not in self.allowed or not self.remaining:
            raise OSError("Account email blocked by local delivery limits")
        self.remaining -= 1
        try:
            async with httpx.AsyncClient(
                trust_env=False, follow_redirects=False, timeout=5
            ) as client:
                response = await client.post(
                    "https://api.resend.com/emails",
                    headers={
                        "Authorization": "Bearer " + self.key.get_secret_value(),
                        "User-Agent": "EaseHiveHR/1.0",
                        "Idempotency-Key": str(uuid4()),
                    },
                    json={
                        "from": "EaseHive HR <noreply@easehivehr.com.ng>",
                        "to": [recipient],
                        "subject": subject,
                        "text": body,
                        "html": html,
                    },
                )
                if response.status_code in (200, 201):
                    UUID(str(response.json()["id"]))
                    return
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            pass
        # Keep provider responses, request objects and keys out of exception chains.
        raise OSError("Account email delivery could not be confirmed")


def account_mailer(environment: str) -> LocalSmtpTransport:
    settings = LocalEmailSettings()
    provider = os.getenv("EASEHR_EMAIL_PROVIDER", "mailpit")
    if provider == "mailpit":
        return LocalSmtpTransport(settings)
    if (
        provider != "resend"
        or environment != "development"
        or settings.environment != "development"
    ):
        raise RuntimeError("Unsupported account email provider or environment")
    path = Path(".env.resend")
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
        raise RuntimeError("Create a private .env.resend file with permissions 600")
    try:
        return LocalSmtpTransport(settings, account_sender=Resend(_Credentials()))
    except ValueError:
        pass
    raise RuntimeError("Check the Resend key and recipient list in .env.resend")
