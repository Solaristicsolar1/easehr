import asyncio
import os
import secrets
from email import policy
from email.parser import BytesParser
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from easehr.integrations.email.config import LocalEmailSettings
from easehr.integrations.email.smtp import (
    LocalSmtpTransport,
    build_verification_message,
)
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


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/verify",
        "http://127.0.0.1.example.com/verify",
        "http://user:secret@127.0.0.1/verify",
        "http://127.0.0.1/verify?token=untrusted",
        "http://127.0.0.1/verify#fragment",
    ],
)
def test_local_email_rejects_untrusted_verification_url(clean_env, monkeypatch, url):
    monkeypatch.setenv("EASEHR_VERIFICATION_URL", url)
    with pytest.raises(ValidationError, match="verification_url") as error:
        LocalEmailSettings()
    assert url not in str(error.value)


@pytest.mark.parametrize("host", ["127.0.0.1", "[::1]", "localhost"])
def test_local_verification_destinations(clean_env, host):
    url = f"http://{host}:8000/verify"
    assert str(LocalEmailSettings(verification_url=url).verification_url) == url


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

    raw = "a" * 64  # Synthetic fixture for readable MIME assertion failures.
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
    assert message["Subject"] == "Verify your EaseHive HR email"
    assert message["Message-ID"]

    parsed = BytesParser(policy=policy.default).parsebytes(message.as_bytes())
    assert parsed.get_content_type() == "multipart/alternative"
    plain, html = parsed.iter_parts()
    assert plain.get_content_type() == "text/plain"
    assert html.get_content_type() == "text/html"
    link = f"{LocalEmailSettings().verification_url}#token={raw}"
    assert link in plain.get_content().splitlines()
    assert f'href="{link}"' in html.get_content()
    for part in (plain, html):
        assert "30 minutes" in part.get_content()
    assert all(raw not in str(value) for value in parsed.values())


@pytest.mark.parametrize(
    "recipient",
    [
        "a@example.com,b@example.com",
        "a@example.com\r\nBcc: b@example.com",
        "a,b@example.com",
    ],
)
def test_verification_rejects_invalid_recipient(clean_env, recipient):
    with pytest.raises(ValueError, match="single verification recipient"):
        build_verification_message(
            LocalEmailSettings(),
            VerificationMail(recipient, SecretStr(secrets.token_hex(32))),
        )


def test_verification_escapes_link(clean_env):
    settings = LocalEmailSettings(verification_url="http://127.0.0.1/a&b")
    message = build_verification_message(
        settings,
        VerificationMail("a@example.com", SecretStr("a&b")),
    )
    plain, html = message.iter_parts()
    assert "/a&b#token=a%26b" in plain.get_content()
    assert '/a&amp;b#token=a%26b"' in html.get_content()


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
            if any(address["Address"] == recipient for address in message["To"])
        )

        response = client.get(f"/api/v1/message/{captured['ID']}")
        response.raise_for_status()

        body = response.json()
        token_present = raw in body["Text"] and raw in body["HTML"]

    assert captured["Subject"] == "Verify your EaseHive HR email"
    assert token_present


def test_candidate_mailpit_delivery(clean_env, monkeypatch):
    url = os.getenv("EASEHR_TEST_MAILPIT_URL")
    if not url:
        pytest.skip("Requires isolated Mailpit")
    monkeypatch.setenv("EASEHR_ENVIRONMENT", "testing")
    monkeypatch.setenv("EASEHR_SMTP_PORT", os.environ["EASEHR_TEST_MAILPIT_PORT"])
    recipient = f"{uuid4().hex}@example.com"
    code = SecretStr(secrets.token_urlsafe(18))
    asyncio.run(
        LocalSmtpTransport(LocalEmailSettings()).candidate_code(recipient, code)
    )
    with httpx.Client(base_url=url, timeout=5) as client:
        captured = next(
            item
            for item in client.get("/api/v1/messages").json()["messages"]
            if any(address["Address"] == recipient for address in item["To"])
        )
        assert captured["Subject"] == "EaseHive HR application code"
        body = client.get(f"/api/v1/message/{captured['ID']}").json()
        delivered = code.get_secret_value() in body["Text"]
        assert delivered


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        ("connect", "failed"),
        ("refused", "failed"),
        ("disconnect", "unknown"),
        ("ok", "accepted"),
    ],
)
def test_interview_smtp_outcome(clean_env, monkeypatch, scenario, expected):
    import smtplib

    class Capture:
        def __init__(self, host, port, timeout):
            assert host == "127.0.0.1"
            if scenario == "connect":
                raise ConnectionRefusedError

        def send_message(self, message):
            assert message["To"] == "ada@example.com"
            assert message.get_content().strip() == "Please choose a time."
            if scenario == "refused":
                raise smtplib.SMTPDataError(550, b"rejected")
            if scenario == "disconnect":
                raise smtplib.SMTPServerDisconnected()

        def close(self):
            pass

    monkeypatch.setattr(smtplib, "SMTP", Capture)
    sender = LocalSmtpTransport(LocalEmailSettings()).interview
    assert asyncio.run(sender("ada@example.com", "Please choose a time.")) == expected
    with pytest.raises(ValueError):
        asyncio.run(sender("ada@company.com", "Practice only"))


def test_interview_mailpit(clean_env, monkeypatch):
    url = os.getenv("EASEHR_TEST_MAILPIT_URL")
    if not url:
        pytest.skip("Requires isolated Mailpit")
    monkeypatch.setenv("EASEHR_ENVIRONMENT", "testing")
    monkeypatch.setenv("EASEHR_SMTP_PORT", os.environ["EASEHR_TEST_MAILPIT_PORT"])
    recipient = f"{uuid4().hex}@example.com"
    body = "Please send two available times."
    assert (
        asyncio.run(LocalSmtpTransport(LocalEmailSettings()).interview(recipient, body))
        == "accepted"
    )
    with httpx.Client(base_url=url, timeout=5) as api:
        captured = [
            item
            for item in api.get("/api/v1/messages").json()["messages"]
            if any(a["Address"] == recipient for a in item["To"])
        ]
        assert len(captured) == 1
        assert captured[0]["Subject"] == "EaseHive HR practice interview invitation"
        assert (
            api.get(f"/api/v1/message/{captured[0]['ID']}").json()["Text"].strip()
            == body
        )


def test_employee_link_separates_invitation_secret(clean_env, monkeypatch):
    sender = LocalSmtpTransport(LocalEmailSettings())
    messages = []

    async def capture(recipient, message, *, kind):
        assert kind == "approve"
        messages.append(message)

    monkeypatch.setattr(sender, "_alert", capture)
    secret = secrets.token_hex(32)
    asyncio.run(
        sender.onboard(
            "worker@example.org",
            "approve",
            SecretStr(secret),
            {"name": "Example", "domain": "example.com", "role": "employee"},
        )
    )
    assert "http://localhost:8765/#invite " in messages[0]
    assert messages[0].endswith("\n\n" + secret)
