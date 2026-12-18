import asyncio
import os
import re
from ipaddress import IPv6Address
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from easehr.core.config import Settings
from easehr.integrations.email.config import LocalEmailSettings
from easehr.integrations.email.smtp import LocalSmtpTransport
from easehr.modules.authentication.outbox import process_one

pytestmark = pytest.mark.anyio
BASE = "/api/v1/auth/email-verification"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(account, app_factory):
    app = app_factory(Settings())
    app.state.session_factory = account[2]
    transport = httpx.ASGITransport(
        app=app, client=(str(IPv6Address(uuid4().int)), 1234)
    )
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def test_verification_round_trip(client, account, caplog):
    uid, _, _, worker = account
    email = f"{uid}@example.com"
    payload = {"email": email.upper()}
    accepted = await client.post(BASE + "/request", json=payload)
    assert accepted.status_code == 202
    sender = LocalSmtpTransport(
        LocalEmailSettings(smtp_port=int(os.environ["EASEHR_TEST_MAILPIT_PORT"]))
    )
    assert await process_one(worker, sender) == "sent"
    async with httpx.AsyncClient(
        base_url=os.environ["EASEHR_TEST_MAILPIT_URL"], trust_env=False
    ) as inbox:
        items = (await inbox.get("/api/v1/messages")).json()["messages"]
        item = next(m for m in items if m["To"][0]["Address"] == email)
        body = (await inbox.get("/api/v1/message/" + item["ID"])).json()["Text"]
    link = urlsplit(re.search(r"http://\S+", body).group())
    assert not link.query and link.path == BASE + "/confirm"
    token = parse_qs(link.fragment)["token"][0]
    page = await client.get(link.path)
    assert page.status_code == 200
    assert page.headers["cache-control"] == "no-store"
    assert page.headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert "Confirm my email" in page.text
    assert token not in page.text
    caplog.set_level("INFO")

    async def confirm():
        return await client.post(link.path, json={"token": token})

    responses = await asyncio.gather(confirm(), confirm())
    assert sorted(r.status_code for r in responses) == [200, 400]
    assert all("set-cookie" not in r.headers and token not in r.text for r in responses)
    assert token not in caplog.text and email not in caplog.text
    assert "verification.confirmed" in caplog.text
    assert "verification.rejected" in caplog.text
    assert (await client.post(BASE + "/resend", json=payload)).json() == accepted.json()
    assert await process_one(worker, sender) == "idle"


async def test_generic_responses(client, account):
    uid, owner, _, _ = account
    email = f"{uid}@example.com"

    async def request(address):
        response = await client.post(BASE + "/resend", json={"email": address})
        assert response.status_code == 202
        return response.content

    expected = await request("missing@example.com")
    assert await request(email) == expected
    assert await request(email) == expected
    async with owner.begin() as db:
        await db.execute(
            text("UPDATE public.users SET disabled_at=now() WHERE id=:uid"),
            {"uid": uid},
        )
    assert await request(email) == expected


async def test_source_limit_is_shared(client):
    async def send(i):
        return await client.post(
            BASE + ("/request" if i % 2 else "/resend"),
            json={"email": f"{uuid4()}@example.com"},
            headers={"X-Forwarded-For": f"192.0.2.{i}"},
        )

    responses = await asyncio.gather(*(send(i) for i in range(21)))
    assert sorted(r.status_code for r in responses) == [202] * 20 + [429]
    assert (
        next(r for r in responses if r.status_code == 429).headers["retry-after"]
        == "60"
    )
    assert (
        await client.post(BASE + "/confirm", json={"token": "a" * 64})
    ).status_code == 400


async def test_account_limit_and_expiry(client, account):
    uid, owner, _, _ = account
    email = f"{uid}@example.com"

    async def request(address):
        return await client.post(BASE + "/request", json={"email": address})

    for _ in range(5):
        assert (await request(email)).status_code == 202
    async with owner.begin() as db:
        await db.execute(
            text("DELETE FROM public.verification_outbox WHERE user_id=:uid"),
            {"uid": uid},
        )
    assert (await request(email.upper())).status_code == 202
    async with owner.begin() as db:
        assert not await db.scalar(
            text(
                "SELECT EXISTS (SELECT FROM public.verification_outbox WHERE user_id=:uid)"
            ),
            {"uid": uid},
        )
        await db.execute(
            text(
                "UPDATE public.verification_limits SET expires_at=now() WHERE bucket=sha256(convert_to(:key,'UTF8'))"
            ),
            {"key": "address:" + email},
        )
    assert (await request(email)).status_code == 202
    async with owner.begin() as db:
        assert await db.scalar(
            text(
                "SELECT EXISTS (SELECT FROM public.verification_outbox WHERE user_id=:uid)"
            ),
            {"uid": uid},
        )


async def test_strict_inputs_and_redaction(client):
    marker = "private-input"
    for path, payload in [
        ("request", {"email": marker}),
        ("resend", {"email": "a@example.com", "extra": marker}),
        ("confirm", {"token": marker}),
        ("confirm", {"token": 123}),
    ]:
        response = await client.post(f"{BASE}/{path}", json=payload)
        assert response.status_code == 422
        assert marker not in response.text
    assert (
        await client.post(BASE + "/confirm", json={"token": "a" * 3000})
    ).status_code == 413
    assert (await client.post(BASE + "/confirm", content=marker)).status_code == 415


async def test_limit_privileges(account):
    _, _, app, worker = account
    for sessions in (app, worker):
        async with sessions.begin() as db:
            assert not await db.scalar(
                text(
                    "SELECT has_table_privilege(current_user,'public.verification_limits','SELECT,INSERT,UPDATE,DELETE')"
                )
            )
            assert not await db.scalar(
                text(
                    "SELECT has_function_privilege(current_user,'public.take_verification_slot(bytea,integer,interval)','EXECUTE')"
                )
            )
    with pytest.raises(DBAPIError) as denied:
        async with worker.begin() as db:
            await db.execute(
                text("SELECT public.request_email_verification('unknown@example.com')")
            )
    assert denied.value.orig.sqlstate == "42501"


async def test_expired_link_is_generic(client, account):
    uid, owner, _, worker = account
    await client.post(BASE + "/request", json={"email": f"{uid}@example.com"})
    sent = []

    async def capture(mail):
        sent.append(mail)

    assert await process_one(worker, capture) == "sent"
    async with owner.begin() as db:
        await db.execute(
            text("""
            UPDATE public.email_verifications
            SET issued_at=issued_at-interval '31 minutes',
                expires_at=expires_at-interval '31 minutes' WHERE user_id=:uid
        """),
            {"uid": uid},
        )
    expired = await client.post(
        BASE + "/confirm", json={"token": sent[0].token.get_secret_value()}
    )
    unknown = await client.post(BASE + "/confirm", json={"token": "f" * 64})
    assert expired.status_code == unknown.status_code == 400
    assert expired.content == unknown.content


async def test_unavailable_limiter_fails_closed(app_factory, caplog):
    class Unavailable:
        def begin(self):
            raise OSError("private-connection-detail")

    app = app_factory(Settings(environment="testing"))
    app.state.session_factory = Unavailable()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as api:
        result = await api.post(BASE + "/request", json={"email": "fake@example.com"})
    assert result.status_code == 503
    assert "private-connection-detail" not in result.text + caplog.text
