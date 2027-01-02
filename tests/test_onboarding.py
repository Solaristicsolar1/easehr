import asyncio
import secrets
import time
from uuid import uuid4

import httpx
import pyotp
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from easehr.modules.authentication.account_app import app
from easehr.modules.authentication.login import ORIGIN
from easehr.modules.authentication.sessions import COOKIE, issue

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def flow(account, mfa, monkeypatch):
    uid, owner, *_ = account
    async with owner.begin() as db:
        await db.execute(
            text(
                "DELETE FROM verification_limits WHERE bucket=sha256('local-passkeys'::bytea)"
            )
        )
    async with mfa[0].sessions.begin() as db:
        token = (await issue(db, uid, "totp", "", "")).secret.get_secret_value()
        weak = (await issue(db, uid, "totp", "", "")).secret.get_secret_value()
    inbox = {}

    async def send(address, action, code, details):
        inbox[action] = (address, code.get_secret_value(), details)

    monkeypatch.setattr(app.state, "service", mfa[0], raising=False)
    monkeypatch.setattr(app.state, "onboard", send, raising=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=ORIGIN,
        headers={"origin": ORIGIN},
    ) as client:

        async def post(action, body, cookie=token):
            return await client.post(
                "/onboarding/" + action,
                json=body,
                headers={"cookie": f"{COOKIE}={cookie}"},
            )

        try:
            yield post, inbox, weak
        finally:
            async with owner.begin() as db:
                await db.execute(
                    text("DELETE FROM company_requests WHERE applicant=:uid"),
                    {"uid": uid},
                )
                org = await db.scalar(
                    text("""SELECT id FROM organisations WHERE domain='example.com'
                        OR (personal_workspace AND id IN (
                            SELECT organisation_id FROM memberships WHERE user_id=:uid AND role='root_owner'
                        ))"""),
                    {"uid": uid},
                )
                if org:
                    for stmt in (
                        "DELETE FROM access_policies WHERE organisation_id=:org",
                        "DELETE FROM permission_log WHERE organisation_id=:org",
                        "DELETE FROM invitations WHERE organisation_id=:org",
                        "DELETE FROM memberships WHERE organisation_id=:org",
                        "DELETE FROM positions WHERE organisation_id=:org",
                        "DELETE FROM organisations WHERE id=:org",
                    ):
                        await db.execute(text(stmt), {"org": org})
                await db.execute(
                    text(
                        "DELETE FROM verification_limits WHERE bucket=sha256(convert_to('domain:example.com','UTF8'))"
                    )
                )


async def register(flow):
    post, inbox, _ = flow
    company = {"name": "Green Farm", "display_name": "Ada"}
    assert (await post("register", company, "")).status_code == 403
    assert (await post("register", company)).json() == {"sent": True}
    address, code, _ = inbox["register"]
    assert address == "postmaster@example.com"
    assert (await post("verify", {"code": "0" * 64})).status_code == 403
    result = await post("verify", {"code": code})
    assert result.status_code == 200
    assert result.json()["role"] == "root_owner"
    assert (await post("verify", {"code": code})).status_code == 403
    org = {"organisation_id": result.json()["organisation_id"]}
    position = await post(
        "position", {**org, "department": "Operations", "title": "Assistant"}
    )
    assert position.status_code == 200
    return org, position.json()["id"]


async def test_expired_authenticator_setup(flow, account):
    post, inbox, _ = flow
    email = f"{uuid4()}@example.com"
    await post("signup", {"email": email}, "")
    result = await post("setup", {"code": inbox["signup"][1]}, "")
    setup = result.json()
    assert setup["ttl"] == 600
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE signups SET expires_at=now() WHERE email=:email"),
            {"email": email},
        )
    data = {
        "code": setup["ticket"],
        "password": secrets.token_urlsafe(32),
        "otp": pyotp.TOTP(setup["key"]).now(),
    }
    assert (await post("complete", data, "")).status_code == 403


async def signup(flow, address, route="signup"):
    post, inbox, _ = flow
    assert (await post(route, {"email": address}, "")).status_code == 200
    proof = {"code": inbox["signup"][1]}
    result = await post("setup", proof, "")
    assert result.status_code == 200
    assert (await post("setup", proof, "")).status_code == 403
    otp = pyotp.TOTP(result.json()["key"])
    password = secrets.token_urlsafe(32)
    data = {"code": result.json()["ticket"], "password": password, "otp": otp.now()}
    assert (await post("complete", {**data, "otp": "invalid"}, "")).status_code == 400
    assert (await post("complete", {**data, "otp": "abcdef"}, "")).status_code == 403
    result = await post("complete", data, "")
    assert result.status_code == 200 and "set-cookie" not in result.headers
    assert len(result.json()["backups"]) == 10
    assert (await post("complete", data, "")).status_code == 403
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=ORIGIN,
        headers={"origin": ORIGIN},
    ) as client:
        creds = {"email": address, "password": password}
        assert (await client.post("/login", json=creds)).status_code == 403
        login = await client.post(
            "/login", json={**creds, "code": otp.at(int(time.time()) + 30)}
        )
        assert login.status_code == 200
        return login.cookies[COOKIE], result.json()["user_id"]


async def test_first_day(flow, account, caplog):
    post, inbox, _ = flow
    org, position = await register(flow)
    email = f"{uuid4()}@example.org"
    new = {
        **org,
        "display_name": "Ben",
        "position_id": position,
        "email": email,
        "role": "employee",
    }
    assert (await post("invite", {**new, "role": "root_owner"})).status_code == 400
    assert (
        await post("invite", {**new, "position_id": str(uuid4())})
    ).status_code == 403
    result = await post("invite", new)
    assert result.status_code == 200 and "approve" not in inbox
    item = {**org, "id": result.json()["id"]}
    assert (await post("approve", item)).status_code == 200
    assert (await post("approve", item)).status_code == 403
    code = inbox["approve"][1]
    assert (await post("accept", {"code": code})).status_code == 403
    assert (await post("employee", {"email": f"{uuid4()}@example.org"}, "")).json() == {
        "requested": True
    }
    assert "signup" not in inbox
    cookie, uid = await signup(flow, email, "employee")
    # Even a valid pending code must stop working if another company was joined.
    other = {"org": uuid4(), "uid": uid}
    async with account[1].begin() as db:
        await db.execute(
            text("INSERT INTO organisations(id,name) VALUES(:org,'Other')"), other
        )
        await db.execute(
            text(
                "INSERT INTO memberships(organisation_id,user_id,role,display_name) VALUES(:org,:uid,'employee','Ben')"
            ),
            other,
        )
    try:
        for action in ("preview", "accept"):
            assert (await post(action, {"code": code}, cookie)).status_code == 403
        assert (
            await post("register", {"name": "Another", "display_name": "Ben"}, cookie)
        ).status_code == 403
    finally:
        async with account[1].begin() as db:
            await db.execute(
                text("DELETE FROM memberships WHERE organisation_id=:org"), other
            )
            await db.execute(text("DELETE FROM organisations WHERE id=:org"), other)
    assert (
        await post("join-policy", {**org, "required": True}, cookie)
    ).status_code == 403
    assert (await post("join-policy", {**org, "required": True})).status_code == 403
    assert (await post("preview", {"code": code}, cookie)).status_code == 200

    async def invited(user):
        async with account[1].begin() as db:
            return await db.scalar(
                text(
                    "SELECT public.has_invitation(id) FROM login_sessions WHERE user_id=:uid"
                ),
                {"uid": user},
            )

    assert await invited(uid)
    assert not await invited(account[0])
    for factory in account[2:]:
        async with factory.begin() as db:
            assert not await db.scalar(
                text(
                    "SELECT has_function_privilege(current_user,'public.has_invitation(uuid)','EXECUTE')"
                )
            )
    assert (
        await post("position", {**org, "department": "IT", "title": "Lead"}, cookie)
    ).status_code == 403
    results = await asyncio.gather(
        *(post("accept", {"code": code}, cookie) for _ in range(2))
    )
    assert sorted(r.status_code for r in results) == [200, 403]
    assert not await invited(uid)
    accepted = next(r.json() for r in results if r.status_code == 200)
    assert accepted["role"] == "employee" and accepted["employee_number"].startswith(
        "E-"
    )
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text("SELECT count(*) FROM memberships WHERE organisation_id=:org"),
                {"org": org["organisation_id"]},
            )
            == 2
        )
        assert (
            await db.scalar(
                text("SELECT position_id FROM memberships WHERE user_id=:uid"),
                {"uid": uid},
            )
            is not None
        )
    assert code not in caplog.text and cookie not in caplog.text


@pytest.mark.parametrize(
    "stop",
    ["cancel", "archive", "expire", "owner_change", "password_change", "privileged"],
)
async def test_invitation_stops(flow, account, stop, mfa):
    post, inbox, _ = flow
    org, position = await register(flow)
    email = f"{uuid4()}@example.org"
    role = "admin" if stop == "privileged" else "employee"
    details = {
        **org,
        "display_name": "Ben",
        "position_id": position,
        "email": email,
        "role": role,
    }
    if role == "admin":
        reviewer, _ = await first_reviewer(flow, account, mfa, org, position)
        item = (await post("invite", details, reviewer)).json()
    else:
        item = (await post("invite", details)).json()
    assert (await post("approve", {**org, **item})).status_code == 200
    cookie, _ = await signup(flow, email)
    if stop == "privileged":
        # A fresh TOTP is sufficient after separate proposal and owner approval.
        accepted = await post("accept", {"code": inbox["approve"][1]}, cookie)
        assert accepted.status_code == 200 and accepted.json()["role"] == "admin"
        return
    if stop == "cancel":
        assert (await post("cancel", {**org, **item})).status_code == 200
    elif stop == "archive":
        assert (await post("archive", {**org, "id": position})).status_code == 200
    elif stop == "expire":
        async with account[1].begin() as db:
            await db.execute(
                text("UPDATE invitations SET expires_at=now() WHERE id=:id"), item
            )
    elif stop == "password_change":
        async with account[1].begin() as db:
            await db.execute(
                text(
                    "UPDATE password_credentials SET password_changed_at=now() WHERE user_id=:uid"
                ),
                {"uid": account[0]},
            )
    elif stop == "owner_change":
        async with account[1].begin() as db:
            await db.execute(
                text(
                    "UPDATE memberships SET suspended=true WHERE organisation_id=:organisation_id"
                ),
                org,
            )
    assert (
        await post("accept", {"code": inbox["approve"][1]}, cookie)
    ).status_code == 403


async def test_concurrent_signup(flow, account):
    post, inbox, _ = flow
    address = f"{uuid4()}@example.com"
    results = await asyncio.gather(
        *(post("signup", {"email": value}, "") for value in (address, address.upper()))
    )
    assert all(r.json() == {"requested": True} for r in results)
    setup = (await post("setup", {"code": inbox["signup"][1]}, "")).json()
    data = {
        "code": setup["ticket"],
        "otp": pyotp.TOTP(setup["key"]).now(),
        "password": secrets.token_urlsafe(32),
    }
    results = await asyncio.gather(*(post("complete", data, "") for _ in range(2)))
    assert sorted(r.status_code for r in results) == [200, 403]
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text("SELECT count(*) FROM users WHERE lower(email)=:address"),
                {"address": address},
            )
            == 1
        )
        await db.execute(
            text(
                "DELETE FROM password_credentials WHERE user_id IN (SELECT id FROM users WHERE email=:address)"
            ),
            {"address": address},
        )
        await db.execute(
            text("DELETE FROM users WHERE email=:address"), {"address": address}
        )


async def test_existing_identity_is_never_reset(flow, account):
    post, inbox, _ = flow
    uid, owner, *_ = account
    query = text("SELECT password_hash FROM password_credentials WHERE user_id=:uid")
    async with owner.begin() as db:
        original = await db.scalar(query, {"uid": uid})
    email = f"{uid}@example.com"
    for address in (f" {email.upper()} ", email):
        result = await post("signup", {"email": address}, "")
        assert result.status_code == 200 and result.json() == {"requested": True}
        assert "signup" not in inbox
    async with owner.begin() as db:
        assert not await db.scalar(
            text("SELECT count(*) FROM signups WHERE email=:email"), {"email": email}
        )
        assert await db.scalar(query, {"uid": uid}) == original
        assert not await db.scalar(
            text("SELECT count(*) FROM mfa_factors WHERE user_id=:uid"), {"uid": uid}
        )


async def test_browser_enrol_and_join(flow):
    import shutil

    from playwright.async_api import async_playwright

    post, inbox, _ = flow
    org, position = await register(flow)
    email = f"{uuid4()}@example.org"
    invite = (
        await post(
            "invite",
            {
                **org,
                "display_name": "Jai",
                "email": email,
                "role": "employee",
                "position_id": position,
            },
        )
    ).json()
    assert (await post("approve", {**org, **invite})).status_code == 200
    async with (
        async_playwright() as runner,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN
        ) as client,
    ):
        browser = await runner.chromium.launch(
            executable_path=shutil.which("google-chrome") or shutil.which("chromium")
        )
        try:
            page = await browser.new_page()
            page.set_default_timeout(10000)

            async def route_request(route):
                request = route.request
                response = await client.request(
                    request.method,
                    request.url,
                    headers=await request.all_headers(),
                    content=request.post_data_buffer,
                )
                await route.fulfill(
                    status=response.status_code,
                    headers=dict(response.headers),
                    body=response.content,
                )

            await page.route(ORIGIN + "/**", route_request)
            await page.goto(ORIGIN + "/onboarding")
            await page.fill("#email", email)
            await page.click("#request button")
            await page.get_by_text("Check your inbox", exact=False).wait_for()
            await page.fill("#proof", inbox["signup"][1])
            await page.click("#setup button")
            await page.wait_for_selector("#seed")
            otp = pyotp.TOTP(await page.inner_text("#seed"))
            password = secrets.token_urlsafe(32)
            await page.fill("#password", password)
            await page.fill("#otp", otp.now())
            await page.click("#finish button")
            await page.wait_for_selector("#backups")
            assert await page.inner_text("#seed") == ""
            await page.click("#done")
            await page.wait_for_url(ORIGIN + "/login")
            await page.fill("#email", email)
            await page.fill("#password", password)
            await page.fill("#code", otp.at(int(time.time()) + 30))
            await page.click("form button")
            await page.wait_for_selector("#account")
            await page.goto(ORIGIN + "/onboarding")
            await page.click('[data-tab="join"]')
            await page.fill("#inviteCode", inbox["approve"][1])
            await page.click("#preview button")
            await page.wait_for_selector("#details")
            assert "example.com" in await page.inner_text("#details")
            await page.click("#accept")
            await page.get_by_text("Joined Green Farm", exact=False).wait_for()
        finally:
            await browser.close()


async def test_onboarding_grants(flow, account, mfa):
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            assert not await db.scalar(
                text(
                    "SELECT has_function_privilege(current_user,'public.first_reviewer(uuid,uuid,text)','EXECUTE')"
                )
            )
            assert not await db.scalar(
                text(
                    "SELECT has_function_privilege(current_user,'public.onboard_core(uuid,text,uuid,uuid,text,text,text,text,text,uuid,bytea)','EXECUTE')"
                )
            )
            assert await db.scalar(
                text(
                    "SELECT has_function_privilege(current_user,'public.invited_email(text)','EXECUTE')"
                )
            ) is (factory is mfa[0].sessions)
            for table in (
                "company_requests",
                "positions",
                "invitations",
                "memberships",
            ):
                assert not await db.scalar(
                    text(
                        "SELECT has_table_privilege(current_user,CAST(:t AS text),'SELECT,UPDATE,DELETE,INSERT,TRUNCATE')"
                    ),
                    {"t": table},
                )
            assert await db.scalar(
                text(
                    "SELECT has_function_privilege(current_user,'public.onboard(uuid,text,uuid,uuid,text,text,text,text,text,uuid,bytea)','EXECUTE')"
                )
            ) is (factory is mfa[0].sessions)


async def test_hr_requires_owner_approval(flow, account, mfa):
    post, inbox, _ = flow
    org, position = await register(flow)
    address = f"{uuid4()}@example.org"
    _, uid = await signup(flow, address)
    async with mfa[0].sessions.begin() as db:
        hr = (await issue(db, uid, "totp", "", "")).secret.get_secret_value()
    details = {
        **org,
        "display_name": "HR lead",
        "position_id": position,
        "role": "hr",
        "email": address,
    }
    reviewer, _ = await first_reviewer(flow, account, mfa, org, position)
    proposal = (await post("invite", details, reviewer)).json()
    assert (await post("approve", {**org, **proposal})).status_code == 200
    assert (await post("accept", {"code": inbox["approve"][1]}, hr)).status_code == 200
    details["email"] = f"{uuid4()}@example.org"
    assert (await post("invite", details, hr)).status_code == 403
    request = await post("invite", {**details, "role": "employee"}, hr)
    assert request.status_code == 200
    item = {**org, **request.json()}
    assert (await post("approve", item, hr)).status_code == 403
    pending = (await post("list", org)).json()["pending"]
    assert pending[0]["id"] == item["id"] and pending[0]["state"] == "requested"
    assert (await post("approve", item)).status_code == 200
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE memberships SET suspended=true WHERE user_id=:uid"),
            {"uid": uid},
        )
        assert (
            await db.scalar(
                text("SELECT state FROM invitations WHERE id=:id"), request.json()
            )
            == "cancelled"
        )


async def test_signup_mailpit(flow, account):
    import os
    import re

    from easehr.integrations.email.config import LocalEmailSettings
    from easehr.integrations.email.smtp import LocalSmtpTransport

    post, _, _ = flow
    sender = LocalSmtpTransport(
        LocalEmailSettings(smtp_port=int(os.environ["EASEHR_TEST_MAILPIT_PORT"]))
    )
    # The flow fixture already restores this Starlette state entry at teardown.
    app.state.onboard = sender.onboard
    address = f"{uuid4()}@example.org"
    result = await post("signup", {"email": address}, "")
    assert result.json() == {"requested": True}
    async with httpx.AsyncClient(
        base_url=os.environ["EASEHR_TEST_MAILPIT_URL"], trust_env=False
    ) as client:
        messages = (await client.get("/api/v1/messages")).json()["messages"]
        item = next(m for m in messages if m["To"][0]["Address"] == address)
        body = (await client.get("/api/v1/message/" + item["ID"])).json()["Text"]
        code = re.search(r"[0-9a-f]{64}", body).group()
    assert code not in result.text
    async with account[1].begin() as db:
        fingerprint = await db.scalar(
            text("SELECT fingerprint FROM signups WHERE email=:email"),
            {"email": address},
        )
        assert fingerprint != bytes.fromhex(code)
        await db.execute(
            text("UPDATE signups SET expires_at=now() WHERE email=:email"),
            {"email": address},
        )
    assert (await post("setup", {"code": code}, "")).status_code == 403


async def strong_session(mfa, uid):
    async with mfa[0].sessions.begin() as db:
        return (await issue(db, uid, "totp", "", "")).secret.get_secret_value()


async def first_reviewer(flow, account, mfa, org, position):
    post, inbox, _ = flow
    email = f"{uuid4()}@example.org"
    cookie, uid = await signup(flow, email)
    details = {
        **org,
        "position_id": position,
        "role": "employee",
        "email": email,
        "display_name": "Pat",
    }
    item = (await post("invite", details)).json()
    assert (await post("approve", {**org, **item})).status_code == 200
    assert (
        await post("accept", {"code": inbox["approve"][1]}, cookie)
    ).status_code == 200
    appoint = text("SELECT first_reviewer(:organisation_id,:uid,:email)")
    params = {**org, "uid": uid, "email": email}
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE login_sessions SET created_at=now()-interval '6 minutes' WHERE user_id=:uid"
            ),
            {"uid": uid},
        )
        assert not await db.scalar(appoint, params)
    old = await strong_session(mfa, uid)
    async with account[1].begin() as db:
        assert not await db.scalar(appoint, {**params, "email": "wrong@example.org"})
        assert await db.scalar(appoint, params)
        assert not await db.scalar(appoint, params)
    assert (await post("list", org, old)).status_code == 403
    inbox.pop("approve")
    return await strong_session(mfa, uid), uid


async def test_separate_privileged_decisions(flow, account, mfa):
    post, inbox, _ = flow
    org, position = await register(flow)
    reviewer, uid = await first_reviewer(flow, account, mfa, org, position)
    assert (await post("list", org, reviewer)).json()["role"] == "security"
    assert (
        await post("list", {"organisation_id": str(uuid4())}, reviewer)
    ).status_code == 403
    details = {
        **org,
        "position_id": position,
        "email": f"{uuid4()}@example.org",
        "display_name": "Kim",
    }
    assert (
        await post("invite", {**details, "role": "employee"}, reviewer)
    ).status_code == 403
    for role in ("manager", "admin", "hr", "security"):
        proposal = {**details, "role": role, "email": f"{uuid4()}@example.org"}
        assert (await post("invite", proposal)).status_code == 403
        item = {**org, **(await post("invite", proposal, reviewer)).json()}
        assert (await post("approve", item, reviewer)).status_code == 403
        assert "approve" not in inbox
        pending = (await post("list", org)).json()["pending"]
        assert pending[0]["issuer"] == uid and pending[0]["role"] == role
        with pytest.raises(IntegrityError, match="independent_privileged_approval"):
            async with account[1].begin() as db:
                await db.execute(
                    text(
                        "UPDATE invitations SET state='sent',approver=issuer,fingerprint=sha256(id::text::bytea) WHERE id=:id"
                    ),
                    item,
                )
        responses = await asyncio.gather(post("approve", item), post("approve", item))
        assert sorted(r.status_code for r in responses) == [200, 403]
        inbox.pop("approve")
        async with account[1].begin() as db:
            events = (
                await db.execute(
                    text(
                        "SELECT actor,action FROM company_events WHERE invitation_id=:id ORDER BY occurred_at"
                    ),
                    item,
                )
            ).all()
            assert [(str(actor), action) for actor, action in events] == [
                (uid, "invite"),
                (str(account[0]), "approve"),
            ]
        assert (await post("cancel", item, reviewer)).status_code == 200


async def test_reviewer_revocation(flow, account, mfa):
    post, inbox, _ = flow
    org, position = await register(flow)
    reviewer, uid = await first_reviewer(flow, account, mfa, org, position)
    email = f"{uuid4()}@example.org"
    _, recipient = await signup(flow, email)
    cookie = await strong_session(mfa, recipient)
    proposal = {
        **org,
        "position_id": position,
        "role": "security",
        "email": email,
        "display_name": "Kim",
    }
    item = {**org, **(await post("invite", proposal, reviewer)).json()}
    assert (await post("approve", item)).status_code == 200
    code = {"code": inbox["approve"][1]}
    assert (await post("preview", code, cookie)).status_code == 200
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE memberships SET security_reviewer=false WHERE user_id=:uid"),
            {"uid": uid},
        )
        assert await db.scalar(
            text(
                "SELECT state='cancelled' AND fingerprint IS NULL FROM invitations WHERE id=:id"
            ),
            item,
        )
        assert await db.scalar(
            text(
                "SELECT reviewer_established FROM organisations WHERE id=:organisation_id"
            ),
            org,
        )
    assert (await post("accept", code, cookie)).status_code == 403
    assert (await post("list", org, reviewer)).status_code == 403
    # A fresh employee with authenticator MFA cannot reopen first-time setup.
    request = (await post("invite", {**proposal, "role": "employee"})).json()
    assert (await post("approve", {**org, **request})).status_code == 200
    assert (
        await post("accept", {"code": inbox["approve"][1]}, cookie)
    ).status_code == 200
    async with account[1].begin() as db:
        assert not await db.scalar(
            text("SELECT first_reviewer(:organisation_id,:uid,:email)"),
            {**org, "uid": recipient, "email": email},
        )


@pytest.mark.parametrize(
    "delivery",
    ["company", "expired", "personal", "gmail.com", "outlook.com", "yahoo.com"],
)
async def test_versioned_company_workspace(flow, mfa, account, delivery):
    import os
    import runpy
    import shutil
    from pathlib import Path

    from playwright.async_api import async_playwright, expect

    if os.getenv("EASEHR_TEST_WEB") != "1":
        pytest.skip("requires npm run build")
    server = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "scripts/serve_accounts.py")
    )["app"]
    server.state.service = mfa[0]
    server.state.onboard = app.state.onboard
    _, inbox, weak = flow
    automatic = delivery.endswith(".com")
    totp_only = delivery not in {"company", "expired"}
    address = f"{account[0]}@{delivery if automatic else 'example.com'}"
    if automatic:
        async with account[1].begin() as db:
            await db.execute(
                text("UPDATE users SET email=:address WHERE id=:uid"),
                {"address": address, "uid": account[0]},
            )
            # Changing the fixture email clears verification and revokes its sessions.
            await db.execute(
                text("UPDATE users SET email_verified_at=now() WHERE id=:uid"),
                {"uid": account[0]},
            )
    async with mfa[0].sessions.begin() as db:
        if automatic:
            weak = (await issue(db, mfa[1], "totp", "", "")).secret.get_secret_value()
        owner = (await issue(db, mfa[1], "totp", "", "")).secret.get_secret_value()
    headers = {"origin": ORIGIN, "cookie": f"{COOKIE}={owner}"}
    base = "/api/v1/companies/"
    async with (
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=server), base_url=ORIGIN
        ) as api,
        async_playwright() as runner,
    ):
        assert (
            await api.post(base + "list", headers=headers, json={})
        ).status_code == 401
        sessions = (
            await api.post("/api/v1/auth/sessions", headers=headers, json={})
        ).json()
        headers["x-easehr-session"] = next(
            s["id"] for s in sessions["sessions"] if s["current"]
        )
        listing = await api.post(base + "list", headers=headers, json={})
        assert listing.json()["personal_email"] is automatic
        assert address not in listing.text
        stale = {**headers, "cookie": f"{COOKIE}={weak}"}
        assert (
            await api.post(base + "list", headers=stale, json={})
        ).status_code == 401
        assert (
            await api.post(
                base + "register",
                headers=stale,
                json={"name": "Sample", "display_name": "Ada"},
            )
        ).status_code == 401
        assert not inbox
        assert (
            await api.post(base + "signup", headers=headers, json={})
        ).status_code == 403
        assert (
            await api.post(
                base + "directory",
                headers=headers,
                json={"organisation_id": str(uuid4())},
            )
        ).status_code == 403
        browser = await runner.chromium.launch(
            executable_path=shutil.which("google-chrome") or shutil.which("chromium")
        )
        page = await browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(type(error).__name__))
        page.set_default_timeout(10000)

        seed = None

        async def bridge(route):
            nonlocal seed
            req = route.request
            assert req.url.startswith(ORIGIN + "/") and "?" not in req.url
            api.cookies.clear()
            reply = await api.request(
                req.method,
                req.url,
                headers=await req.all_headers(),
                content=req.post_data_buffer,
            )
            if seed and req.url == ORIGIN + "/":
                reply.headers["set-cookie"] = (
                    f"{COOKIE}={seed}; Path=/; Secure; HttpOnly; SameSite=Strict"
                )
                seed = None
            await route.fulfill(
                status=reply.status_code,
                headers=dict(reply.headers),
                body=reply.content,
            )

        await page.route("**/*", bridge)

        async def enter(token):
            nonlocal seed
            await page.context.clear_cookies()
            seed = token
            await page.goto(ORIGIN + "/")
            await page.get_by_text("Welcome to EaseHive HR", exact=True).wait_for()

        await enter(weak if totp_only else owner)
        await page.get_by_role("button", name="Register a company").click()
        await page.get_by_label("Company name").fill("Green Farm")
        await page.get_by_label("Your display name").fill("Ada")
        if automatic:
            await expect(page.get_by_role("radio")).to_have_count(0)
            await expect(
                page.get_by_text("We’ll send a code", exact=False)
            ).to_be_visible()
        else:
            await expect(
                page.get_by_role("radio", name="Use my company email")
            ).to_be_checked()
            if delivery == "personal":
                await page.get_by_role("radio", name="Use my personal email").check()
        await page.get_by_text("Send company code").click()
        await page.get_by_label("Company code").wait_for()
        assert inbox["register"][0] == (
            address if totp_only else "postmaster@example.com"
        )
        await expect(
            page.get_by_text(
                "Check your inbox"
                if totp_only
                else "Ask your company’s email administrator",
                exact=False,
            )
        ).to_be_visible()
        await page.get_by_label("Company code").fill(inbox["register"][1])
        await page.get_by_text("Verify and create company").click()
        await expect(page.locator("h1").first).to_have_text("Green Farm")
        nav = page.get_by_role("navigation", name="Founder workspace")
        await expect(nav).to_be_visible()
        if delivery == "gmail.com":
            await nav.get_by_role("button", name="Recruitment").click()
            await expect(
                page.locator('[data-founder="Recruitment"]')
            ).to_be_in_viewport()
            await expect(
                page.get_by_role("region", name="Vacancy drafting")
            ).to_be_visible()
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await expect(
                page.get_by_text("Company snapshot", exact=True)
            ).to_have_count(0)
            await expect(nav.locator("[aria-current=page]")).to_have_text("Recruitment")
            await page.go_back()
            await expect(
                page.get_by_text("Company snapshot", exact=True)
            ).to_be_visible()
            await page.go_forward()
            await expect(
                page.get_by_role("region", name="Vacancy drafting")
            ).to_be_visible()
            await page.set_viewport_size({"width": 375, "height": 812})
            await page.emulate_media(color_scheme="dark")
            assert await page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            )
            await nav.locator(".founderToggle").click()
            await nav.get_by_role("button", name="Onboarding").click()
            await page.get_by_label("Department").fill("Product")
            await page.get_by_label("Job title").fill("Designer")
            await page.get_by_role("button", name="Create position").click()
            await expect(page.get_by_text("Designer · Product")).to_be_visible()
            await nav.locator(".founderToggle").click()
            await (
                nav.locator("#founderLinks")
                .get_by_role("button", name="Permissions")
                .click()
            )
            await page.get_by_text("Create policy", exact=True).click()
            await page.get_by_label("Policy name").fill("Recruiter")
            await page.get_by_label("Generate AI vacancy previews").check()
            await page.get_by_text("Save policy", exact=True).click()
            await expect(page.get_by_text("Recruiter", exact=True)).to_be_visible()
            await nav.locator(".founderToggle").click()
            await (
                nav.locator("#founderLinks")
                .get_by_role("button", name="Overview")
                .click()
            )
            await page.get_by_role("button", name="Refresh totals").click()
            await expect(page.get_by_text("Designer · Product")).to_have_count(0)
        record = page.locator("button.orgEntry").filter(has_text="Ada")
        if totp_only:
            if await nav.locator(".founderToggle").is_visible():
                await nav.locator(".founderToggle").click()
            await (
                nav.locator("#founderLinks")
                .get_by_role("button", name="Employees")
                .click()
            )
            await expect(record).to_be_visible()
            if await nav.locator(".founderToggle").is_visible():
                await nav.locator(".founderToggle").click()
            await (
                nav.locator("#founderLinks")
                .get_by_role("button", name="Settings")
                .click()
            )
            await expect(
                page.get_by_role("button", name="Manage invitations")
            ).to_be_visible()
            await expect(page.get_by_text("All companies")).to_have_count(0)
            await expect(page.get_by_text("Register a company")).to_have_count(0)
            await browser.close()
            assert not errors
            return
        if delivery == "expired":
            for label in (
                "AI Agent Centre",
                "Recruitment",
                "Attendance",
                "Documents",
                "Leave management",
                "Company policies",
                "Settings",
                "Overview",
                "Employees",
            ):
                await nav.get_by_role("button", name=label, exact=True).click()
                await expect(
                    nav.locator("#founderLinks [aria-current=page]").filter(
                        has_text=label
                    )
                ).to_be_visible()
            await record.click()
            await expect(page.get_by_text("Ada · Agreement history")).to_be_visible()
            await page.get_by_role("button", name="Company overview").click()
            await expect(record).to_be_visible()
            # The MFA check can age out while the company is already open.
            async with account[1].begin() as db:
                await db.execute(
                    text(
                        "UPDATE login_sessions SET created_at=now()-interval '6 minutes' WHERE user_id=:uid"
                    ),
                    {"uid": account[0]},
                )
            await record.click()
            await expect(
                page.get_by_role("alert").filter(
                    has_text="We couldn’t open agreement history"
                )
            ).to_be_visible()
            await page.goto(ORIGIN + "/companies#employees")
            await page.reload()
            await expect(
                page.get_by_text("open the record within five minutes", exact=False)
            ).to_be_visible()
            await expect(record).to_have_count(0)
            await browser.close()
            assert not errors
            return
        await nav.get_by_role("button", name="AI Agent Centre").click()
        await page.get_by_label("Onboarding mode").select_option("autonomous")
        await page.get_by_text("Save onboarding mode").click()
        await expect(page.get_by_text("Onboarding settings saved.")).to_be_visible()
        await nav.get_by_role("button", name="EaseHive HR overview").click()
        await expect(page.get_by_text("Company snapshot", exact=True)).to_be_visible()
        await nav.get_by_role("button", name="Onboarding", exact=True).click()
        await page.get_by_role("button", name="Manage invitations").click()
        async with account[1].begin() as db:
            org = str(
                await db.scalar(
                    text("SELECT id FROM organisations WHERE domain='example.com'")
                )
            )
        await page.get_by_label("Department").fill("Operations")
        await page.get_by_label("Job title").fill("Assistant")
        await page.get_by_text("Add position", exact=True).click()
        email = f"{uuid4()}@example.org"
        await page.get_by_label("Full name").fill("Ben")
        await page.get_by_label("Work email").fill(email)
        position = await page.get_by_label("Job position").input_value()
        forged = {
            "organisation_id": org,
            "email": email,
            "display_name": "Ben",
            "position_id": position,
            "role": "admin",
        }
        assert (
            await api.post(base + "invite", json=forged, headers=headers)
        ).status_code == 403
        await page.get_by_text("Propose invitation").click()
        await page.get_by_text("Ben", exact=True).click()
        assert "approve" not in inbox
        await expect(
            page.get_by_text("Policy search or the model is unavailable.", exact=False)
        ).to_be_visible()
        assert "approve" not in inbox
        await page.get_by_text("Approve and send invitation link", exact=True).click()
        await page.get_by_text("Invitation sent", exact=False).wait_for()
        assert inbox["approve"][0] == email
        code = inbox["approve"][1]
        await page.context.clear_cookies()
        await page.goto(ORIGIN + "/#invite")
        await expect(
            page.get_by_text("Use the email address on your invitation.")
        ).to_be_visible()
        await page.fill("#email", email)
        await page.click("form .primary")
        await page.wait_for_selector("#code")
        await page.fill("#code", inbox["signup"][1])
        await page.click("form .primary")
        await page.get_by_text("Can’t scan? Show setup key").click()
        otp = pyotp.TOTP(await page.inner_text("#seed"))
        password = secrets.token_urlsafe(24)
        await page.fill("#password", password)
        await page.fill("#code", otp.now())
        await page.click("form .primary")
        await page.get_by_text("View codes", exact=True).click()
        await page.get_by_role("checkbox").check()
        await page.get_by_role("button", name="Continue", exact=True).click()
        await page.fill("#email", email)
        await page.fill("#password", password)
        await page.fill("#code", otp.at(int(time.time()) + 30))
        await page.click("form .primary")
        await page.get_by_label("Invitation code").wait_for()
        employee = next(
            c["value"] for c in await page.context.cookies() if c["name"] == COOKIE
        )
        await page.set_viewport_size({"width": 360, "height": 780})
        await page.emulate_media(color_scheme="dark")
        assert not await page.get_by_text("Register a company").count()
        await page.get_by_label("Invitation code").fill(code)
        await page.get_by_text("Review invitation", exact=True).click()
        await expect(page.locator("main")).to_contain_text("Operations")
        await page.get_by_text("Accept and join").click()
        await page.get_by_text("Joined Green Farm", exact=False).wait_for()
        await expect(page.locator("h1").first).to_have_text("Green Farm")
        await page.get_by_text("Ben", exact=True).wait_for()
        await expect(nav).to_have_count(0)
        await expect(
            page.get_by_role("button", name="View my documents")
        ).to_be_visible()
        assert await page.get_by_role("button", name="Manage invitations").count() == 0
        assert await page.get_by_text("Ada", exact=True).count() == 0
        assert await page.evaluate(
            "document.documentElement.scrollWidth<=innerWidth && !localStorage.length && !sessionStorage.length"
        )
        employee_headers = {"origin": ORIGIN, "cookie": f"{COOKIE}={employee}"}
        sessions = (
            await api.post("/api/v1/auth/sessions", headers=employee_headers, json={})
        ).json()
        employee_headers["x-easehr-session"] = next(
            s["id"] for s in sessions["sessions"] if s["current"]
        )
        assert (
            await api.post(
                base + "manage", json={"organisation_id": org}, headers=employee_headers
            )
        ).status_code == 403
        await page.goto(ORIGIN + "/companies#join")
        await expect(page.locator("h1").first).to_have_text("Green Farm")
        await expect(page.get_by_label("Invitation code")).to_have_count(0)
        await page.get_by_role("button", name="Sign out", exact=True).click()
        await expect(page.locator("h1").first).to_have_text("Welcome back")
        assert (
            await api.post("/api/v1/auth/sessions", headers=employee_headers, json={})
        ).status_code == 401
        assert not errors
        await browser.close()


async def test_owner_registration_with_totp(flow, account):
    post, inbox, token = flow
    company = {"name": "Green Farm", "display_name": "Ada"}
    assert (await post("register", company, token)).status_code == 200
    address, code, _ = inbox["register"]
    assert address == "postmaster@example.com"
    assert (await post("verify", {"code": "0" * 64}, token)).status_code == 403
    created = await post("verify", {"code": code}, token)
    assert created.status_code == 200 and created.json()["role"] == "root_owner"
    assert (await post("verify", {"code": code}, token)).status_code == 403
    org = {"organisation_id": created.json()["organisation_id"]}
    position = {**org, "department": "People", "title": "Recruiter"}
    assert (await post("add-position", position, "")).status_code == 403
    assert (
        await post("add-position", {**position, "organisation_id": str(uuid4())}, token)
    ).status_code == 403
    snapshot = (await post("add-position", position, token)).json()
    assert snapshot["positions"] == 1 and snapshot["added"] and snapshot["people"] == 1
    assert not (await post("add-position", position, token)).json()["added"]
    assert (await post("list", org, token)).status_code == 200
    assert (
        await post("register", {**company, "personal": True}, token)
    ).status_code == 403
    assert (
        await post("join-policy", {**org, "required": True}, token)
    ).status_code == 403
    async with account[1].begin() as db:
        assert not await db.scalar(
            text("SELECT bound_pair FROM login_sessions WHERE user_id=:uid"),
            {"uid": account[0]},
        )


async def test_stale_owner_mfa_cannot_verify(flow, account):
    post, inbox, token = flow
    company = {"name": "Green Farm", "display_name": "Ada"}
    assert (await post("register", company, token)).status_code == 200
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE login_sessions SET created_at=now()-interval '6 minutes' WHERE user_id=:uid"
            ),
            {"uid": account[0]},
        )
    assert (
        await post("verify", {"code": inbox["register"][1]}, token)
    ).status_code == 403


@pytest.mark.parametrize(
    "host", ["gmail.com", "outlook.com", "yahoo.com", "example.org"]
)
async def test_personal_company_isolation(flow, account, mfa, host):
    post, inbox, _ = flow
    ids = [uuid4(), uuid4()]
    sessions = []
    codes = []
    orgs = []
    try:
        for uid in ids:
            email = f"{uid}@{host}"
            async with account[1].begin() as db:
                await db.execute(
                    text(
                        "INSERT INTO users(id,email,email_verified_at) VALUES (:uid,:email,now())"
                    ),
                    {"uid": uid, "email": email},
                )
                await db.execute(
                    text(
                        "INSERT INTO password_credentials(user_id,password_hash) SELECT :uid,password_hash FROM password_credentials WHERE user_id=:source"
                    ),
                    {"uid": uid, "source": account[0]},
                )
            async with mfa[0].sessions.begin() as db:
                token = (await issue(db, uid, "totp", "", "")).secret.get_secret_value()
            sessions.append(token)
            body = {
                "name": "Green Farm",
                "display_name": "Ada",
                "personal": host == "example.org",
            }
            assert (await post("register", body, token)).status_code == 200
            address, code, _ = inbox["register"]
            assert address == email
            codes.append(code)
        assert (
            await post("verify", {"code": codes[1]}, sessions[0])
        ).status_code == 403
        for token, code in zip(sessions, codes, strict=True):
            result = await post("verify", {"code": code}, token)
            assert result.status_code == 200
            orgs.append(result.json()["organisation_id"])
        assert orgs[0] != orgs[1]
        async with account[1].begin() as db:
            for uid, org in zip(ids, orgs, strict=True):
                assert await db.scalar(
                    text(
                        "SELECT personal_workspace AND domain IS NULL FROM organisations WHERE id=:org"
                    ),
                    {"org": org},
                )
                access = await db.scalar(
                    text(
                        "SELECT public.company_access(id,NULL) FROM login_sessions WHERE user_id=:uid"
                    ),
                    {"uid": uid},
                )
                assert [item["id"] for item in access["companies"]] == [org]
    finally:
        async with account[1].begin() as db:
            for uid in ids:
                await db.execute(
                    text("DELETE FROM company_requests WHERE applicant=:uid"),
                    {"uid": uid},
                )
                await db.execute(
                    text("DELETE FROM memberships WHERE user_id=:uid"), {"uid": uid}
                )
                await db.execute(
                    text("DELETE FROM password_credentials WHERE user_id=:uid"),
                    {"uid": uid},
                )
                await db.execute(text("DELETE FROM users WHERE id=:uid"), {"uid": uid})
            for org in orgs:
                await db.execute(
                    text("DELETE FROM organisations WHERE id=:org"), {"org": org}
                )


async def test_key_signup_rejects_replay_and_invalid_proof(flow, account):
    post, inbox, _ = flow
    email = f"{uuid4()}@example.org"
    await post("signup", {"email": email}, "")
    request = {
        "method": "security-key",
        "code": inbox["signup"][1],
        "password": secrets.token_urlsafe(30),
    }
    for route in ("key-setup", "key-confirm"):
        assert (await post(route, request, "")).status_code == 403
    # The email ticket can still be used for the regular authenticator setup.
    assert (await post("setup", {"code": request["code"]}, "")).status_code == 200
    async with account[1].begin() as db:
        await db.execute(
            text("DELETE FROM signups WHERE email=:email"), {"email": email}
        )


async def test_owner_snapshot_is_scoped(flow, account):
    post, inbox, weak = flow
    body = {"name": "Green Farm", "display_name": "Owner"}
    await post("register", body, weak)
    org = (await post("verify", {"code": inbox["register"][1]}, weak)).json()[
        "organisation_id"
    ]
    async with account[1].begin() as db:
        other = await db.scalar(
            text("INSERT INTO organisations(name) VALUES ('Other') RETURNING id")
        )
        try:
            session = await db.scalar(
                text("SELECT id FROM login_sessions WHERE user_id=:uid"),
                {"uid": account[0]},
            )
            stmt = text("SELECT public.owner_workspace(:sid,:org,NULL,NULL)")
            assert not await db.scalar(stmt, {"sid": session, "org": other})
            assert (await db.scalar(stmt, {"sid": session, "org": org}))["people"] == 1
            await db.execute(
                text(
                    "UPDATE memberships SET suspended=true WHERE organisation_id=:org"
                ),
                {"org": org},
            )
            assert not await db.scalar(stmt, {"sid": session, "org": org})
        finally:
            await db.execute(
                text("DELETE FROM organisations WHERE id=:other"), {"other": other}
            )


async def test_founder_limit_survives_transfer_and_concurrent_requests(flow, account):
    post, inbox, token = flow
    body = {"name": "Only Company", "display_name": "Ada", "personal": True}
    assert (await post("register", body, token)).status_code == 200
    proof = {"code": inbox["register"][1]}
    responses = await asyncio.gather(*(post("verify", proof, token) for _ in range(2)))
    assert sorted(r.status_code for r in responses) == [200, 403]
    uid = account[0]
    async with account[1].begin() as db:
        await db.execute(
            text(
                "DELETE FROM verification_limits WHERE bucket=sha256(convert_to('workspace:'||CAST(:uid AS text),'UTF8'))"
            ),
            {"uid": str(uid)},
        )
    assert (await post("register", body, token)).status_code == 403
    # Exercise the historical check independently of active ownership.
    async with account[1].begin() as db, db.begin_nested() as savepoint:
        await db.execute(
            text("UPDATE memberships SET role='employee' WHERE user_id=:uid"),
            {"uid": uid},
        )
        assert (
            await db.scalar(
                text(
                    "SELECT count(*) FROM company_events WHERE actor=:uid AND action='company_created' AND allowed"
                ),
                {"uid": uid},
            )
            == 1
        )
        from easehr.modules.authentication.sessions import issue

        await issue(db, uid, "totp", "", "")
        assert await db.scalar(
            text(
                "SELECT bool_and(NOT public.can_found(id)) FROM login_sessions WHERE user_id=:uid"
            ),
            {"uid": uid},
        )
        await savepoint.rollback()


async def test_signup_delivery_privacy(flow, account):
    post, _, _ = flow
    address = f"{uuid4()}@example.org"
    calls = []

    async def blocked(recipient, *args):
        calls.append(recipient)
        raise OSError("Blocked")

    # The flow fixture restores the original Starlette state.
    app.state.onboard = blocked
    response = await post("signup", {"email": address}, "")
    assert response.status_code == 200 and response.json() == {"requested": True}
    assert calls == [address]
    async with account[1].begin() as db:
        assert not await db.scalar(
            text("SELECT 1 FROM signups WHERE email=:email"), {"email": address}
        )
