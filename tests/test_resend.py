import asyncio
import json
import secrets
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from easehr.integrations.email.resend import account_mailer


@pytest.fixture
def live(clean_env, monkeypatch):
    key = "re_" + secrets.token_hex(20)
    path = Path(".env.resend")
    path.write_text(
        f"EASEHR_RESEND_API_KEY={key}\nEASEHR_RESEND_RECIPIENTS=owner@example.org,worker@example.org\n"
    )
    path.chmod(0o600)
    monkeypatch.setenv("EASEHR_EMAIL_PROVIDER", "resend")
    return path, key


def test_resend_opt_in(live, monkeypatch):
    path, key = live
    with pytest.raises(RuntimeError):
        account_mailer("testing")
    path.chmod(0o644)
    with pytest.raises(RuntimeError):
        account_mailer("development")
    path.chmod(0o600)
    path.write_text(path.read_text().replace("owner@example.org", "*"))
    with pytest.raises(RuntimeError) as exc:
        account_mailer("development")
    assert key not in str(exc.value) and exc.value.__context__ is None
    monkeypatch.delenv("EASEHR_EMAIL_PROVIDER")
    assert account_mailer("development")._account_sender is None


def test_resend_account_routes(live, monkeypatch):
    _, key = live
    requests = []

    async def capture(self, url, **kwargs):
        assert url == "https://api.resend.com/emails"
        assert not self.trust_env and not self.follow_redirects
        assert kwargs["headers"]["Authorization"] == "Bearer " + key
        requests.append(kwargs["json"])
        return httpx.Response(200, json={"id": str(uuid4())})

    monkeypatch.setattr(httpx.AsyncClient, "post", capture)
    mailer = account_mailer("development")
    code = SecretStr(secrets.token_hex(32))
    for action in ("signup", "register", "approve"):
        asyncio.run(
            mailer.onboard(
                "owner@example.org",
                action,
                code,
                {
                    "personal": True,
                    "name": "<unsafe>",
                    "domain": "example.org",
                    "role": "employee",
                },
            )
        )
    asyncio.run(mailer.notify_mfa("worker@example.org", "activated"))
    assert len(requests) == 4
    for data in requests:
        assert data["from"] == "EaseHive HR <noreply@easehivehr.com.ng>"
        assert "<unsafe>" not in data["html"]
        assert code.get_secret_value() not in data["subject"]
        assert key not in json.dumps(data)
    assert requests[-1]["to"] == ["worker@example.org"]
    assert "&lt;unsafe&gt;" in requests[1]["html"]
    assert 'href="http://localhost:8765/#invite"' in requests[2]["html"]
    for data in requests[:3]:
        assert (
            code.get_secret_value() in data["text"]
            and code.get_secret_value() in data["html"]
        )
    with pytest.raises(OSError):
        asyncio.run(mailer.notify_mfa("other@example.org", "activated"))
    for _ in range(16):
        asyncio.run(mailer.notify_mfa("owner@example.org", "activated"))
    with pytest.raises(OSError):
        asyncio.run(mailer.notify_mfa("owner@example.org", "activated"))
    assert len(requests) == 20


@pytest.mark.parametrize("status", [200, 302, 403, 429, 500, None])
def test_resend_no_retry_or_fallback(live, monkeypatch, status):
    _, key = live
    calls = []

    async def fail(self, url, **kwargs):
        calls.append(url)
        if status is None:
            raise httpx.ReadTimeout(key)
        return httpx.Response(status, json={"id": key})

    monkeypatch.setattr(httpx.AsyncClient, "post", fail)
    mailer = account_mailer("development")
    monkeypatch.setattr(mailer, "_send", lambda _: pytest.fail("SMTP fallback"))
    with pytest.raises(OSError) as exc:
        asyncio.run(mailer.notify_mfa("owner@example.org", "activated"))
    assert len(calls) == 1
    assert key not in str(exc.value) and exc.value.__context__ is None
