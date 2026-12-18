import asyncio
from hashlib import sha256
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

from easehr.modules.authentication.passkey_app import app
from easehr.modules.authentication.passkeys import ORIGIN
from easehr.modules.authentication.sessions import COOKIE, issue

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(monkeypatch, mfa):
    monkeypatch.setattr(app.state, "service", mfa[0], raising=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="https://localhost:8765",
        headers={"origin": ORIGIN},
    ) as client:
        yield client


def credentials(setup_key):
    start, _ = setup_key
    return {
        "email": f"{start.uid}@example.com",
        "password": start.password.get_secret_value(),
        "code": start.code.get_secret_value(),
    }


async def login(client, setup_key):
    response = await client.post("/login", json=credentials(setup_key))
    assert response.status_code == 200
    assert response.json() == {"signed_in": True}
    return response.cookies[COOKIE]


async def test_session_cookie_and_logout(client, setup_key, account, caplog):
    caplog.set_level("INFO")
    response = await client.post("/login", json=credentials(setup_key))
    cookie = response.headers["set-cookie"]
    assert all(
        s in cookie
        for s in ("HttpOnly", "Secure", "SameSite=strict", "Path=/", "Max-Age=28800")
    )
    assert "Domain=" not in cookie
    token = response.cookies[COOKIE]
    async with account[1].begin() as db:
        stored = await db.scalar(
            text("SELECT token_hash FROM login_sessions WHERE user_id=:id"),
            {"id": account[0]},
        )
        assert stored == sha256(token.encode()).digest()
    data = (await client.post("/sessions", json={})).json()
    assert data["sessions"][0]["method"] == "totp"
    assert data["sessions"][0]["current"]
    assert token not in str(data) + caplog.text
    assert (await client.post("/logout", json={})).json()["signed_out"]
    assert COOKIE not in client.cookies
    assert (
        await client.post("/sessions", json={}, headers={"cookie": f"{COOKIE}={token}"})
    ).status_code == 401


async def test_simultaneous_logins_use_otp_once(client, setup_key):
    responses = await asyncio.gather(
        *(client.post("/login", json=credentials(setup_key)) for _ in range(2))
    )
    assert sorted(r.status_code for r in responses) == [200, 403]


async def test_generic_denials(client, setup_key):
    data = credentials(setup_key)
    bodies = []
    for change in (
        {"email": "unknown@example.com"},
        {"password": "incorrect"},
        {"code": ""},
    ):
        response = await client.post("/login", json=data | change)
        assert response.status_code == 403
        assert "set-cookie" not in response.headers
        bodies.append(response.content)
    assert len(set(bodies)) == 1


async def test_no_factor_no_session(client, mfa):
    _, uid, password, _ = mfa
    response = await client.post(
        "/login",
        json={"email": f"{uid}@example.com", "password": password.get_secret_value()},
    )
    assert response.status_code == 403
    assert not client.cookies


@pytest.mark.parametrize(
    "change",
    ["idle", "absolute", "password", "suspend", "address", "factor", "passkey"],
)
async def test_session_invalidation(client, setup_key, account, change):
    await login(client, setup_key)
    stmt = {
        "idle": "UPDATE login_sessions SET created_at=now()-interval '16 minutes',last_seen=now()-interval '15 minutes' WHERE user_id=:id",
        "absolute": "UPDATE login_sessions SET created_at=now()-interval '8 hours' WHERE user_id=:id",
        "password": "UPDATE password_credentials SET password_changed_at=now() WHERE user_id=:id",
        "suspend": "UPDATE users SET disabled_at=now() WHERE id=:id",
        "address": "UPDATE users SET email=:email WHERE id=:id",
        "factor": "UPDATE mfa_factors SET active_id=gen_random_uuid() WHERE user_id=:id",
        "passkey": "INSERT INTO passkeys(id,user_id,credential_id,public_key,counter,backup_eligible,name) VALUES(gen_random_uuid(),:id,uuid_send(gen_random_uuid()),uuid_send(gen_random_uuid()),0,false,'test')",
    }[change]
    async with account[1].begin() as db:
        await db.execute(
            text(stmt), {"id": account[0], "email": f"{uuid4()}@example.com"}
        )
    assert (await client.post("/sessions", json={})).status_code == 401
    assert not client.cookies


async def test_logout_all_and_individual_revocation(client, setup_key, mfa):
    service, uid, _, _ = mfa
    await login(client, setup_key)
    async with service.sessions.begin() as db:
        other = await issue(db, uid, "totp", "Firefox/1", "")
        third = await issue(db, uid, "totp", "Chrome/1", "")
    sessions = (await client.post("/sessions", json={})).json()["sessions"]
    assert len(sessions) == 3
    target = next(s["id"] for s in sessions if s["browser"] == "Firefox")
    assert (await client.post("/revoke", json={"id": target})).json()["removed"]

    async def check(grant):
        return (
            await client.post(
                "/sessions",
                json={},
                headers={"cookie": f"{COOKIE}={grant.secret.get_secret_value()}"},
            )
        ).status_code

    raw = client.cookies[COOKIE]
    assert await check(other) == 401
    client.cookies.set(COOKIE, raw, domain="localhost.local")
    assert await check(third) == 200
    assert (await client.post("/logout-all", json={})).status_code == 200
    assert await check(third) == 401


async def test_no_cross_account_revocation(client, setup_key, account, mfa):
    await login(client, setup_key)
    uid = uuid4()
    async with account[1].begin() as db:
        await db.execute(
            text("INSERT INTO users(id,email) VALUES(:uid,:email)"),
            {"uid": uid, "email": f"{uid}@example.com"},
        )
        await issue(db, uid, "totp", "Other", "")
        target = await db.scalar(
            text("SELECT id FROM login_sessions WHERE user_id=:uid"), {"uid": uid}
        )
    try:
        response = await client.post("/revoke", json={"id": str(target)})
        assert response.json() == {"removed": False}
        async with account[1].begin() as db:
            assert await db.scalar(
                text("SELECT EXISTS(SELECT FROM login_sessions WHERE id=:id)"),
                {"id": target},
            )
    finally:
        async with account[1].begin() as db:
            await db.execute(text("DELETE FROM users WHERE id=:uid"), {"uid": uid})


async def test_csrf_and_database_privileges(client, setup_key, account):
    await login(client, setup_key)
    assert (
        await client.post(
            "/logout-all", json={}, headers={"origin": "http://localhost:9999"}
        )
    ).status_code == 403
    assert (await client.post("/sessions", json={})).status_code == 200
    for factory in account[2:]:
        async with factory.begin() as db:
            assert not await db.scalar(
                text("""
                SELECT has_table_privilege(current_user,'public.login_sessions','SELECT,INSERT,UPDATE,DELETE')
                    OR has_function_privilege(current_user,'public.login_account(text)','EXECUTE')
            """)
            )


async def test_rotation_and_session_limit(mfa):
    from easehr.modules.authentication.sessions import digest

    service, uid, _, _ = mfa
    async with service.sessions.begin() as db:
        await db.execute(
            text("SELECT * FROM public.lock_mfa_account(:uid)"), {"uid": uid}
        )
        previous = ""
        tokens = []
        for index in range(12):
            grant = await issue(db, uid, "totp", "", previous)
            await db.flush()
            token = grant.secret.get_secret_value()
            tokens.append(digest(token))
            previous = token if index == 9 else ""
        remaining = await db.scalars(
            text("SELECT token_hash FROM login_sessions WHERE user_id=:uid"),
            {"uid": uid},
        )
        assert set(remaining) == set(tokens[1:9] + tokens[10:])


async def test_lost_phone_ends_session_and_prevents_login(client, setup_key, mfa):
    service, uid, password, _ = mfa
    await login(client, setup_key)
    assert await service.begin(uid, password, setup_key[1])
    assert (await client.post("/sessions", json={})).status_code == 401
    assert (await client.post("/login", json=credentials(setup_key))).status_code == 403
