import asyncio
from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import text

from easehr.modules.authentication.login import ORIGIN
from easehr.modules.authentication.sessions import COOKIE, issue

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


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


async def test_company_scope_and_revocation(client, setup_key, companies, account):
    green, blue, red, _ = companies

    async def directory(org, **claims):
        return await client.post(
            "/directory", json={"organisation_id": str(org), **claims}
        )

    assert (await directory(green)).status_code == 401
    await login(client, setup_key)
    listing = (await client.post("/companies", json={})).json()["companies"]
    assert [(c["name"], c["scope"]) for c in listing] == [
        ("Blue School", "self"),
        ("Green Farm", "team"),
    ]
    assert (await directory(green, role="root_owner")).status_code == 400
    assert (await directory(green, user_id=str(uuid4()))).status_code == 400
    assert (await directory(red)).status_code == 403
    assert (await directory(red)).json() == (await directory(uuid4())).json()
    assert [m["name"] for m in (await directory(green)).json()["members"]] == [
        "Ada",
        "Ben",
    ]
    async with account[1].begin() as db:
        assert (
            await db.scalar(
                text(
                    "SELECT count(*) FROM company_events WHERE actor=:uid AND organisation_id=:org AND NOT allowed"
                ),
                {"uid": account[0], "org": red},
            )
            == 2
        )
        await db.execute(
            text(
                "UPDATE memberships SET suspended=true WHERE user_id=:uid AND organisation_id=:org"
            ),
            {"uid": account[0], "org": green},
        )
    assert (await directory(green)).status_code == 403
    assert (await directory(blue)).status_code == 200
    await client.post("/logout", json={})
    assert (await directory(blue)).status_code == 401


async def test_directory_role_changes(client, companies, mfa, account):
    green, blue, _, _ = companies
    service, uid, *_ = mfa
    async with service.sessions.begin() as db:
        await db.execute(text("SELECT public.lock_passkey_user(:uid)"), {"uid": uid})
        grant = await issue(db, uid, "totp", "", "")
    client.cookies.set(COOKIE, grant.secret.get_secret_value())

    async def directory(org):
        return await client.post("/directory", json={"organisation_id": str(org)})

    assert [m["name"] for m in (await directory(blue)).json()["members"]] == [
        "Blue Ada"
    ]
    for role, names in (
        ("manager", ["Ada", "Ben"]),
        ("hr", ["Ada", "Ben", "Boss"]),
        ("admin", ["Ada", "Ben", "Boss"]),
        ("employee", ["Ada"]),
    ):
        async with account[1].begin() as db:
            await db.execute(
                text(
                    "UPDATE memberships SET role=:role WHERE organisation_id=:org AND user_id=:uid"
                ),
                {"role": role, "org": green, "uid": uid},
            )
        members = (await directory(green)).json()["members"]
        assert [m["name"] for m in members] == names
        for m in members:
            assert set(m) == (
                {"id", "name", "role"}
                if role == "admin" or m["name"] == "Ada"
                else {"id", "name"}
            )
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE memberships SET suspended=true WHERE role='root_owner' AND organisation_id=:org"
            ),
            {"org": green},
        )
    assert (await directory(green)).status_code == 403
    assert (await directory(blue)).status_code == 200
    # Simulate a newly assigned owner in the isolated fixture.
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE memberships SET role='employee' WHERE organisation_id=:org AND role='root_owner'"
            ),
            {"org": green},
        )
        await db.execute(
            text(
                "UPDATE memberships SET role='root_owner' WHERE organisation_id=:org AND user_id=:uid"
            ),
            {"org": green, "uid": uid},
        )
    assert [m["role"] for m in (await directory(green)).json()["members"]] == [
        "root_owner",
        "employee",
    ]
    assert len((await directory(blue)).json()["members"]) == 1


async def test_company_constraints_and_privileges(companies, account, mfa):
    from sqlalchemy.exc import IntegrityError

    green, blue, _, manager = companies
    for query in (
        "UPDATE memberships SET manager_id=:manager WHERE organisation_id=:blue",
        "UPDATE memberships SET role='root_owner' WHERE organisation_id=:green AND id=:manager",
        "UPDATE memberships SET role='superuser' WHERE organisation_id=:blue",
    ):
        with pytest.raises(IntegrityError):
            async with account[1].begin() as db:
                await db.execute(
                    text(query), {"manager": manager, "green": green, "blue": blue}
                )
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            for table in ("memberships", "company_events", "organisations"):
                assert not await db.scalar(
                    text(
                        "SELECT has_table_privilege(current_user,CAST(:t AS text),'SELECT,INSERT,UPDATE,DELETE,TRUNCATE')"
                    ),
                    {"t": table},
                )
            assert await db.scalar(
                text(
                    "SELECT has_function_privilege(current_user,'public.company_access(uuid,uuid)','EXECUTE')"
                )
            ) is (factory is mfa[0].sessions)


async def test_directory_shares_local_request_limit(client, mfa):
    async with mfa[0].sessions.begin() as db:
        for _ in range(60):
            assert await db.scalar(text("SELECT public.allow_passkey_source()"))
    assert (await client.post("/companies", json={})).status_code == 429


async def test_security_activity(client, mfa, account):
    from easehr.modules.authentication.sessions import record

    service, uid, *_ = mfa
    assert (await client.post("/security/activity", json={})).status_code == 401
    async with service.sessions.begin() as db:
        await db.execute(text("SELECT public.lock_passkey_user(:uid)"), {"uid": uid})
        for _ in range(2):
            await record(db, uid, "login_denied")
    async with account[1].begin() as db:
        assert not await db.scalar(
            text("SELECT count(*) FROM security_log WHERE subject=:uid"), {"uid": uid}
        )
    async with service.sessions.begin() as db:
        await db.execute(text("SELECT public.lock_passkey_user(:uid)"), {"uid": uid})
        await record(db, uid, "passkey_denied")
        await record(db, uid, "login_denied")
        await issue(db, uid, "totp", "Chrome/1", "")
        await db.flush()
        grant = await issue(db, uid, "totp", "Firefox/2", "")
    client.cookies.set(COOKIE, grant.secret.get_secret_value())
    assert (
        await client.post("/security/activity", json={"user_id": str(uuid4())})
    ).status_code == 400
    result = await client.post("/security/activity", json={})
    assert sorted(i["kind"] for i in result.json()["incidents"]) == [
        "different_browser",
        "login_after_failures",
        "repeated_failures",
    ]
    assert (
        str(uid) not in result.text
        and grant.secret.get_secret_value() not in result.text
    )
    assert (
        await client.post(
            "/security/triage", json={"incident_id": str(uuid4()), "action": "resolved"}
        )
    ).status_code == 400


async def test_security_delivery_and_append_only(client, account, mfa, caplog):
    from sqlalchemy.exc import DBAPIError

    from easehr.modules.authentication.outbox import deliver_notice
    from easehr.modules.authentication.sessions import record

    uid, owner, app_role, worker = account
    async with owner.begin() as db:
        # Isolate this worker exercise from previous disposable accounts.
        await db.execute(text("DELETE FROM security_notices"))
    async with mfa[0].sessions.begin() as db:
        await record(db, uid, "ownership_denied")

    async def offline(*args):
        raise TimeoutError("private delivery details")

    assert await deliver_notice(worker, offline) == "failed"
    assert "private delivery details" not in caplog.text
    assert await deliver_notice(worker, offline) == "idle"
    async with owner.begin() as db:
        await db.execute(
            text("UPDATE security_notices SET available_at=now() WHERE recipient=:uid"),
            {"uid": uid},
        )
    received = []

    async def send(*args):
        received.append(args)

    assert sorted(
        await asyncio.gather(deliver_notice(worker, send), deliver_notice(worker, send))
    ) == ["idle", "sent"]
    assert received == [(f"{uid}@example.com", "ownership_denied", "open")]
    for sql in ("UPDATE security_log SET phase='resolved'", "DELETE FROM security_log"):
        with pytest.raises(DBAPIError, match="append-only"):
            async with owner.begin() as db:
                await db.execute(text(sql))
    for factory in (app_role, worker, mfa[0].sessions):
        async with factory.begin() as db:
            for table in ("security_log", "security_notices"):
                assert not await db.scalar(
                    text(
                        "SELECT has_table_privilege(current_user,CAST(:t AS text),'SELECT,UPDATE,INSERT,DELETE,TRUNCATE')"
                    ),
                    {"t": table},
                )
            assert await db.scalar(
                text(
                    "SELECT has_function_privilege(current_user,'public.next_security_notice()','EXECUTE')"
                )
            ) is (factory is worker)
            assert await db.scalar(
                text(
                    "SELECT has_function_privilege(current_user,'public.security_review(uuid,uuid,uuid,text,bigint)','EXECUTE')"
                )
            ) is (factory is mfa[0].sessions)


async def test_profile_scope_and_assignment(workforce, companies, account):
    call, manager, job, other, _ = workforce
    profile = (await call("self")).json()
    assert profile["email"] == f"{account[0]}@example.com"
    assert (
        profile["number"].startswith("E-")
        and profile["history"][0]["action"] == "joined"
    )
    for role in ("weak", "security", "manager"):
        assert (await call(role)).status_code == 403
    assert (await call("hr", organisation_id=str(companies[1]))).status_code == 403
    assert (await call("owner", member_id=str(uuid4()))).status_code == 403
    assert (await call("hr", role_claim="root_owner")).status_code == 400
    params = {"version": 1, "position_id": job, "manager_id": manager}
    for bad in (
        {"position_id": other},
        {"manager_id": str(companies[3])},
        {"manager_id": str(uuid4())},
    ):
        assert (await call("hr", "assign", **{**params, **bad})).status_code == 403
    assert (await call("owner", "assign", **params)).status_code == 403
    results = await asyncio.gather(
        call("hr", "assign", **params), call("hr", "assign", **params)
    )
    assert sorted(r.status_code for r in results) == [200, 403]
    report = (await call("manager")).json()
    assert report["position"]["department"] == "Sales" and report["manager"] == "Ben"
    assert not {"number", "email", "history", "version", "edit"} & report.keys()
    hr = (await call("hr")).json()
    assert hr["version"] == 2 and hr["edit"] and "email" not in hr
    assert (
        await call("hr", "assign", version=2, position_id=job, manager_id=None)
    ).status_code == 200
    assert (await call("manager")).status_code == 403
    assert len((await call("manager", "list")).json()["members"]) == 1
    assert (await call("self")).json()["history"][1]["manager"] == "Ben"


async def test_departure(workforce, client, companies):
    call, manager, _, _, tokens = workforce
    assert (await call("owner", "terminate", version=1)).status_code == 403
    assert (
        await call("hr", "suspend", version=1, member_id=manager)
    ).status_code == 403
    assert (await call("owner", "suspend", version=1)).status_code == 403
    assert (await call("hr", "suspend", version=1)).status_code == 200
    assert (await call("self")).status_code == 403
    assert (await call("hr", "terminate", version=2)).status_code == 403
    assert (await call("owner", "terminate", version=1)).status_code == 403
    assert (await call("owner")).json()["review"]
    assert (await call("owner", "terminate", version=2)).status_code == 200
    assert (await call("owner", "restore", version=3)).status_code == 403
    record = (await call("hr")).json()
    assert record["terminated_at"] and record["state"] == "terminated"
    assert [row["action"] for row in record["history"]] == [
        "terminate",
        "suspend",
        "joined",
    ]
    assert (
        await client.post(
            "/directory",
            json={"organisation_id": str(companies[0])},
            headers={"cookie": f"{COOKIE}={tokens['self']}"},
        )
    ).status_code == 403


async def test_restore(workforce, account, mfa):
    call, *_ = workforce
    assert (await call("hr", "suspend", version=1)).status_code == 200
    assert (await call("hr", "restore", version=2)).status_code == 403
    assert (await call("owner", "restore", version=2)).status_code == 200
    assert (await call("self")).status_code == 401
    assert (await call("hr")).json()["state"] == "active"
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            assert not await db.scalar(
                text(
                    "SELECT has_table_privilege(current_user,'employment_history','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')"
                )
            )
            assert await db.scalar(
                text(
                    "SELECT has_function_privilege(current_user,'public.workforce(uuid,uuid,text,uuid,integer,uuid,uuid,uuid)','EXECUTE')"
                )
            ) is (factory is mfa[0].sessions)


async def test_workforce_browser(client, workforce, companies):
    import shutil

    from playwright.async_api import async_playwright

    *_, tokens = workforce
    async with async_playwright() as runner:
        browser = await runner.chromium.launch(
            executable_path=shutil.which("google-chrome") or shutil.which("chromium")
        )
        try:
            page = await browser.new_page(viewport={"width": 390, "height": 800})
            page.set_default_timeout(7000)

            async def serve(route):
                request = route.request
                headers = await request.all_headers()
                headers["cookie"] = f"{COOKIE}={tokens['hr']}"
                response = await client.request(
                    request.method,
                    request.url,
                    headers=headers,
                    content=request.post_data_buffer,
                )
                await route.fulfill(
                    status=response.status_code,
                    headers=dict(response.headers),
                    body=response.content,
                )

            await page.route(ORIGIN + "/**", serve)
            await page.goto(ORIGIN + "/workforce")
            await page.locator(f'#people button[data-id="{companies[-1]}"]').click()
            await page.get_by_text("Job assignment").wait_for()
            await page.locator("article select").first.select_option(index=1)
            page.on("dialog", lambda dialog: dialog.accept())
            await page.get_by_text("Save assignment").click()
            await page.get_by_text("Assignment changed", exact=False).wait_for()
            assert await page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            )
            assert "@example.com" not in await page.locator("article").inner_text()
            await page.get_by_role("button", name="View agreements").click()
            await page.get_by_label("Worker relationship").select_option("agency")
            await page.get_by_label("Contract term").select_option("project")
            await page.get_by_label("Effective from").fill("2025-02-01")
            await page.get_by_role("button", name="Save agreement").click()
            await page.get_by_text("Agency worker · Project", exact=True).wait_for()
            assert await page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            )
        finally:
            await browser.close()


async def test_workforce_recovery_boundary(workforce, account, companies):
    call, _, job, *_ = workforce
    org, _, _, member = companies
    case = uuid4()
    async with account[1].begin() as db:
        await db.execute(
            text("""
            INSERT INTO recovery_cases(id,organisation_id,member_id,user_id,hr,state,deadline)
            SELECT :case,organisation_id,:member,:uid,user_id,'requested',now()+interval '1 hour'
            FROM memberships WHERE organisation_id=:org AND role='hr'
        """),
            {"case": case, "member": member, "uid": account[0], "org": org},
        )

    async def state():
        async with account[1].begin() as db:
            return await db.scalar(
                text("SELECT state FROM recovery_cases WHERE id=:case"), {"case": case}
            )

    assert (
        await call("hr", "assign", version=1, position_id=job, manager_id=None)
    ).status_code == 200
    assert await state() == "requested"
    assert (await call("hr", "suspend", version=2)).status_code == 200
    assert await state() == "cancelled"
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE memberships SET suspended=true WHERE organisation_id=:org AND role='hr'"
            ),
            {"org": org},
        )
    assert (await call("owner", "terminate", version=3)).status_code == 403


async def test_worker_agreements(client, workforce, companies, account):
    org, blue, _, member = companies
    tokens = workforce[-1]

    sessions = {}

    async def call(role, action="history", **fields):
        cookie = {"cookie": f"{COOKIE}={tokens[role]}"}
        if role not in sessions:
            result = await client.post("/sessions", json={}, headers=cookie)
            sessions[role] = next(
                row["id"] for row in result.json()["sessions"] if row["current"]
            )
        return await client.post(
            "/agreements",
            json={
                "operation": {
                    "action": action,
                    "organisation_id": str(org),
                    "member_id": str(member),
                    **fields,
                }
            },
            headers={**cookie, "x-easehr-session": sessions[role]},
        )

    change, manager, job, *_ = workforce
    assert (
        await change("hr", "assign", position_id=job, manager_id=manager, version=1)
    ).status_code == 200

    record = {
        "version": 0,
        "relationship": "contractor",
        "term": "fixed",
        "starts_on": "2025-01-01",
        "ends_on": "2025-06-30",
    }
    for role in ("self", "manager", "owner", "weak", "security"):
        assert (await call(role, "record", **record)).status_code == 403
    for role in ("manager", "weak", "security"):
        assert (await call(role)).status_code == 403
    assert (await call("hr", organisation_id=str(blue))).status_code == 403
    wrong_session = await client.post(
        "/agreements",
        json={
            "operation": {
                "action": "record",
                "organisation_id": str(org),
                "member_id": str(member),
                **record,
            }
        },
        headers={
            "cookie": f"{COOKIE}={tokens['hr']}",
            "x-easehr-session": sessions["self"],
        },
    )
    assert wrong_session.status_code == 401
    assert (await call("self")).json() == {"version": 0, "manage": False, "entries": []}
    assert (await call("hr", "record", **record)).json() == {"version": 1}
    assert (await call("hr", "record", **record)).status_code == 403
    for updates in (
        {"ends_on": "2024-01-01"},
        {"ends_on": None},
        {"term": "open"},
        {"starts_on": "2024-12-01"},
    ):
        assert (
            await call("hr", "record", **(record | {"version": 1} | updates))
        ).status_code == 403
    conversion = {
        "version": 1,
        "relationship": "employee",
        "term": "open",
        "starts_on": "2025-07-01",
        "ends_on": None,
    }
    assert (await call("hr", "record", **conversion)).json() == {"version": 2}
    history = (await call("self")).json()
    assert [e["relationship"] for e in history["entries"]] == ["employee", "contractor"]
    assert (await call("owner", before_version=2)).json()["entries"] == history[
        "entries"
    ][1:]
    assert (await workforce[0]("self")).json()["state"] == "active"

    async with account[1].begin() as db:
        for role in ("easehr_mfa", "easehr_runtime", "easehr_mailer"):
            assert not await db.scalar(
                text(
                    "SELECT has_table_privilege(:role,'worker_agreements','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')"
                ),
                {"role": role},
            )
        await db.execute(
            text(
                "UPDATE login_sessions SET created_at=now()-interval '6 minutes' WHERE id=:sid"
            ),
            {"sid": sessions["hr"]},
        )
    assert (await call("hr")).status_code == 403
