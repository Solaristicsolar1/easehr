import asyncio
import os
import secrets
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from easehr.integrations.email.config import LocalEmailSettings
from easehr.integrations.email.smtp import LocalSmtpTransport
from easehr.modules.authentication.email_verification import VerificationMail


def test_local_email_defaults(clean_env):
    settings = LocalEmailSettings()

    assert settings.smtp_host == "127.0.0.1"
    assert settings.smtp_port == 1025
    assert settings.smtp_timeout == 5


def test_local_email_rejects_remote_smtp(clean_env, monkeypatch):
    monkeypatch.setenv("EASEHR_SMTP_HOST", "smtp.example.com")

    with pytest.raises(ValidationError, match="smtp_host"):
        LocalEmailSettings()


def test_local_email_rejects_production(clean_env, monkeypatch):
    monkeypatch.setenv("EASEHR_ENVIRONMENT", "production")

    with pytest.raises(ValidationError, match="environment"):
        LocalEmailSettings()


def test_local_email_rejects_untrusted_verification_url(clean_env, monkeypatch):
    monkeypatch.setenv(
        "EASEHR_VERIFICATION_URL",
        "https://user:secret@example.com/verify?token=untrusted",
    )

    with pytest.raises(ValidationError, match="verification_url"):
        LocalEmailSettings()


def test_smtp_transport(clean_env, monkeypatch):
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent.append(
                {
                    "host": host,
                    "port": port,
                    "timeout": timeout,
                }
            )

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def send_message(self, message):
            sent.append(message)

    monkeypatch.setattr(
        "easehr.integrations.email.smtp.smtplib.SMTP",
        FakeSMTP,
    )

    raw = secrets.token_hex(32)
    recipient = f"{uuid4().hex}@example.com"

    asyncio.run(
        LocalSmtpTransport(LocalEmailSettings())(
            VerificationMail(recipient, SecretStr(raw))
        )
    )

    connection, message = sent

    assert connection == {
        "host": "127.0.0.1",
        "port": 1025,
        "timeout": 5,
    }
    assert message["To"] == recipient
    assert message["From"] == "no-reply@example.com"
    assert message["Subject"] == "Verify your EaseHR email"
    assert message["Message-ID"]

    token_present = raw in message.get_content()

    assert token_present


def test_mailpit_delivery(clean_env, monkeypatch):
    """Deliver an email to the isolated Compose Mailpit service."""

    mailpit_url = os.getenv("EASEHR_TEST_MAILPIT_URL")

    if not mailpit_url:
        pytest.skip("Requires the isolated Compose Mailpit service")

    monkeypatch.setenv("EASEHR_ENVIRONMENT", "testing")
    monkeypatch.setenv(
        "EASEHR_SMTP_PORT",
        os.environ["EASEHR_TEST_MAILPIT_PORT"],
    )

    raw = secrets.token_hex(32)
    recipient = f"{uuid4().hex}@example.com"

    asyncio.run(
        LocalSmtpTransport(LocalEmailSettings())(
            VerificationMail(recipient, SecretStr(raw))
        )
    )

    with httpx.Client(base_url=mailpit_url, timeout=5) as client:
        response = client.get("/api/v1/messages")
        response.raise_for_status()

        captured = next(
            message
            for message in response.json()["messages"]
            if any(
                address["Address"] == recipient
                for address in message["To"]
            )
        )

        response = client.get(f"/api/v1/message/{captured['ID']}")
        response.raise_for_status()

        token_present = raw in response.json()["Text"]

    assert captured["Subject"] == "Verify your EaseHR email"
    assert token_present
