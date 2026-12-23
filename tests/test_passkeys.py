import asyncio
import shutil

import httpx
import pytest
from playwright.async_api import async_playwright
from sqlalchemy import text

from easehr.modules.authentication.passkey_app import app
from easehr.modules.authentication.passkeys import ORIGIN, Finish, Start, begin, finish

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_bootstrap_needs_existing_factor(mfa, setup_key):
    service, uid, password, _ = mfa
    start, _ = setup_key
    assert not await begin(
        service, Start(uid=uid, password=password, action="add", name="key")
    )
    flow = await begin(service, start)
    assert flow["stage"] == "create"
    assert flow["options"]["authenticatorSelection"]["userVerification"] == "required"
    assert not await begin(service, start)


@pytest.mark.parametrize("change", ["expired", "disabled", "credential", "invalid"])
async def test_challenge_consumption(mfa, setup_key, account, change):
    service, uid, _, _ = mfa
    flow = await begin(service, setup_key[0])
    if change != "invalid":
        stmt = {
            "expired": "UPDATE passkey_challenges SET expires_at=now() WHERE user_id=:uid",
            "disabled": "UPDATE users SET disabled_at=now() WHERE id=:uid",
            "credential": "UPDATE password_credentials SET password_changed_at=now() WHERE user_id=:uid",
        }[change]
        async with account[1].begin() as db:
            await db.execute(text(stmt), {"uid": uid})
    assert not await finish(service, Finish(ticket=flow["ticket"], credential={}))
    async with account[1].begin() as db:
        assert not await db.scalar(
            text("SELECT EXISTS (SELECT FROM passkey_challenges WHERE user_id=:uid)"),
            {"uid": uid},
        )


async def test_database_privileges(account):
    for factory in account[2:]:
        async with factory.begin() as db:
            assert not await db.scalar(
                text("""
                SELECT has_table_privilege(current_user,'public.passkeys','SELECT,INSERT,DELETE,UPDATE')
                OR has_table_privilege(current_user,'public.passkey_challenges','SELECT,INSERT,DELETE,UPDATE')
                OR has_function_privilege(current_user,'public.lock_passkey_user(uuid)','EXECUTE')
            """)
            )


async def test_local_origin():
    async with httpx.AsyncClient(
        base_url=ORIGIN, transport=httpx.ASGITransport(app=app)
    ) as client:
        assert (
            await client.post(
                "/start", json={}, headers={"Origin": "http://localhost:8766"}
            )
        ).status_code == 403
        assert (
            await client.get("/", headers={"Host": "example.com"})
        ).status_code == 403
        page = await client.get("/")
        assert page.headers["cache-control"] == "no-store"
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]


async def add_virtual_key(dev, *, synced=False):
    return await dev.send(
        "WebAuthn.addVirtualAuthenticator",
        {
            "options": {
                "protocol": "ctap2",
                "defaultBackupEligibility": synced,
                "defaultBackupState": synced,
                "transport": "usb",
                "hasResidentKey": True,
                "hasUserVerification": True,
                "isUserVerified": True,
                "automaticPresenceSimulation": True,
            }
        },
    )


@pytest.fixture
async def browser():
    path = shutil.which("google-chrome") or shutil.which("chromium")
    async with async_playwright() as runner:
        browser = await runner.chromium.launch(executable_path=path)
        try:
            page = await browser.new_page()
            dev = await page.context.new_cdp_session(page)
            await dev.send("WebAuthn.enable")
            device = await add_virtual_key(dev)
            await page.route(
                "**/*",
                lambda route: route.fulfill(
                    status=200, body="OK", content_type="text/html"
                ),
            )
            await page.goto(ORIGIN)
            yield page, dev, device
        finally:
            await browser.close()


async def answer(page, flow):
    response = await page.evaluate(
        """async ({options, stage})=>{
        const api=PublicKeyCredential;
        const cred=stage==='create'?
            await navigator.credentials.create({publicKey:api.parseCreationOptionsFromJSON(options)}):
            await navigator.credentials.get({publicKey:api.parseRequestOptionsFromJSON(options)});
        return cred.toJSON();
    }""",
        flow,
    )
    return Finish(ticket=flow["ticket"], credential=response)


async def test_chromium_key_proof_and_replay(mfa, setup_key, browser):
    page, _, _ = browser
    service, uid, password, events = mfa
    start, backup = setup_key
    creation = await begin(service, start)
    prove = await finish(service, await answer(page, creation))
    assert prove["stage"] == "prove"
    signed = await answer(page, prove)
    results = await asyncio.gather(finish(service, signed), finish(service, signed))
    assert results.count(None) == 1
    result = next(r for r in results if r)
    assert result["event"] == "passkey_added"
    assert "passkey_added" in events
    assert not await service.begin(uid, password, backup)
    flow = await begin(service, Start(uid=uid, password=password, action="verify"))
    assert flow["stage"] == "authorize"
    verification = await answer(page, flow)
    assert not await finish(service, verification, enrollment_only=True)
    assert (await finish(service, verification))["event"] == "passkey_verified"


async def test_reject_other_origin(mfa, setup_key, browser):
    page, _, _ = browser
    flow = await begin(mfa[0], setup_key[0])
    await page.goto("http://localhost:8766")
    assert not await finish(mfa[0], await answer(page, flow))


async def test_manage_two_keys(mfa, setup_key, browser, account):
    page, dev, device = browser
    service, uid, password, events = mfa
    create = await begin(service, setup_key[0])
    prove = await finish(service, await answer(page, create))
    first = (await finish(service, await answer(page, prove)))["devices"][0]["id"]
    remove = Start(uid=uid, password=password, action="revoke", target=first)
    assert await begin(service, remove) is None

    # Move the synthetic account into a fresh quota window.
    async with account[1].begin() as db:
        await db.execute(
            text("""
            UPDATE verification_limits SET expires_at=now()
            WHERE bucket=sha256('mfa:'::bytea || uuid_send(:uid))
        """),
            {"uid": uid},
        )
    approve = await begin(
        service, Start(uid=uid, password=password, action="add", name="Backup")
    )
    assert approve["stage"] == "authorize"
    create = await finish(service, await answer(page, approve))
    await dev.send("WebAuthn.removeVirtualAuthenticator", device)
    await add_virtual_key(dev)
    prove = await finish(service, await answer(page, create))
    second = await finish(service, await answer(page, prove))
    assert len(second["devices"]) == 2
    check = Start(uid=uid, password=password, action="verify")
    strict = await begin(service, check, require_bound_pair=True)
    assert (await finish(service, await answer(page, strict)))[
        "event"
    ] == "passkey_bound_verified"
    from easehr.modules.authentication.passkeys import start_login
    from easehr.modules.authentication.sessions import Login

    flow = await start_login(
        service, Login(email=f"{uid}@example.com", password=password), "", ""
    )
    assert await finish(service, await answer(page, flow), login=True)
    async with account[1].begin() as db:
        assert await db.scalar(
            text(
                "SELECT bound_pair AND signer_id IN (SELECT id FROM passkeys WHERE user_id=:uid AND NOT backup_eligible) FROM login_sessions WHERE user_id=:uid"
            ),
            {"uid": uid},
        )
        await db.execute(
            text(
                "UPDATE verification_limits SET expires_at=now() WHERE bucket=sha256('mfa:'::bytea || uuid_send(:uid))"
            ),
            {"uid": uid},
        )
    rename = await begin(
        service,
        Start(uid=uid, password=password, action="rename", target=first, name="Old"),
    )
    assert (await finish(service, await answer(page, rename)))["devices"][0][
        "name"
    ] == "Old"
    revoke = await begin(service, remove)
    assert len(revoke["options"]["allowCredentials"]) == 1
    done = await finish(service, await answer(page, revoke))
    assert [k["name"] for k in done["devices"]] == ["Backup"]
    assert await begin(service, check, require_bound_pair=True) is None
    assert events[-3:] == ["passkey_added", "passkey_renamed", "passkey_revoked"]


async def test_browser_page(mfa, setup_key, browser, monkeypatch, companies):
    page, _, _ = browser
    monkeypatch.setattr(app.state, "service", mfa[0], raising=False)
    start, _ = setup_key
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN
    ) as client:

        async def dispatch(route):
            request = route.request
            headers = await request.all_headers()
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

        await page.route(ORIGIN + "/**", dispatch)
        await page.goto(ORIGIN)
        page.set_default_timeout(10000)
        await page.fill("#uid", str(start.uid))
        await page.fill("#password", start.password.get_secret_value())
        await page.fill("#code", start.code.get_secret_value())
        await page.fill("#label", "Virtual test key")
        await page.click("#go")
        await page.click("#next")
        await page.click("#next")
        await page.get_by_text("Success.", exact=False).wait_for()
        assert "Virtual test key" in await page.inner_text("#devices")
        assert "Only one passkey" in await page.inner_text("#status")
        await page.goto(ORIGIN + "/login")
        await page.fill("#email", f"{start.uid}@example.com")
        await page.fill("#password", start.password.get_secret_value())
        await page.click("form button")
        await page.click("#prove")
        await page.get_by_text("This browser", exact=False).wait_for()
        assert not await page.evaluate("document.cookie")
        await page.click("#companies")
        await page.get_by_text("Green Farm · manager · self").click()
        await page.get_by_text("Ada · manager", exact=True).wait_for()
        assert "Ben" not in await page.inner_text("#directory")

        async def unexpected(*args):
            pytest.fail("Refused requests must not send ownership alerts")

        monkeypatch.setattr(app.state, "ownership_notice", unexpected, raising=False)
        await page.get_by_text("Manage company ownership").click()
        await page.select_option("#action", "plan")
        await page.fill("input[name=organisation_id]", str(companies[0]))
        await page.fill("input[name=nominee]", str(companies[3]))
        await page.click("form button")
        assert str(companies[3]) in await page.inner_text("#summary")
        await page.click("#confirm")
        await page.get_by_text(
            "Could not confirm the decision.", exact=False
        ).wait_for()
        await page.goto(ORIGIN + "/login")
        await page.get_by_text("Security activity", exact=True).click()
        await page.get_by_text("Ownership request denied", exact=True).wait_for()
        assert await page.locator("#scope option").count() == 1
        await page.get_by_text("Sign-in and browsers").click()
        await page.click("#logout")
        await page.get_by_text("Signed out.", exact=True).wait_for()


async def test_syncable_credential_and_bad_signature(mfa, setup_key, browser):
    page, dev, device = browser
    await dev.send("WebAuthn.removeVirtualAuthenticator", device)
    await add_virtual_key(dev, synced=True)
    service, uid, password, _ = mfa
    create = await begin(service, setup_key[0])
    proof = await finish(service, await answer(page, create))
    done = await finish(service, await answer(page, proof))
    assert done["devices"][0]["backupEligible"] is True
    check = Start(uid=uid, password=password, action="verify")
    assert not await begin(service, check, require_bound_pair=True)
    request = await begin(service, check)
    signed = await answer(page, request)
    signed.credential["response"]["signature"] = "AAAA"
    assert not await finish(service, signed)


async def test_passkey_approval_is_bound_to_its_purpose(mfa, setup_key, browser):
    from easehr.modules.authentication.passkeys import start_login
    from easehr.modules.authentication.sessions import Login

    page, _, _ = browser
    service, uid, password, _ = mfa
    create = await begin(service, setup_key[0])
    proof = await finish(service, await answer(page, create))
    assert await finish(service, await answer(page, proof))

    login = Login(email=f"{uid}@example.com", password=password, code=setup_key[0].code)
    flow = await start_login(service, login, "", "")
    assert flow["stage"] == "authorize"
    signed = await answer(page, flow)
    assert await finish(service, signed) is None
    assert await finish(service, signed, login=True) is None

    check = await begin(service, Start(uid=uid, password=password, action="verify"))
    assert await finish(service, await answer(page, check), login=True) is None


async def test_supervised_key_recovery(mfa, setup_key, recovery_team, account, browser):
    from easehr.modules.authentication import recovery as rec
    from easehr.modules.authentication.passkeys import start_login
    from easehr.modules.authentication.sessions import Login

    page, dev, device = browser
    service, uid, password, events = mfa
    target, hr, security = recovery_team
    create = await begin(service, setup_key[0])
    proof = await finish(service, await answer(page, create))
    assert await finish(service, await answer(page, proof))
    case = await rec.review(service, hr, rec.Request(**target, evidence="in_person"))
    args = {**target, "case_id": case["case_id"]}
    callback = rec.Review(**args, evidence="verified_callback")
    assert not await rec.review(service, hr, callback)
    assert await rec.review(service, security, callback)
    release = rec.Review(**args, evidence="supervised_handoff")
    assert not await rec.review(service, hr, release)
    assert not await begin(service, Start(uid=uid, password=password, action="verify"))
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE recovery_cases SET ready_at=now()-interval '1 minute' WHERE user_id=:uid"
            ),
            {"uid": uid},
        )
        await db.execute(
            text(
                "UPDATE verification_limits SET expires_at=now() WHERE bucket=sha256('mfa:'::bytea || uuid_send(:uid))"
            ),
            {"uid": uid},
        )
    assert not await rec.review(service, security, release)
    handoff = await rec.review(service, hr, release)
    redeem = rec.Redeem(
        case_id=case["case_id"], password=password, code=handoff["code"]
    )
    flow = await rec.claim(service, redeem)
    assert not await rec.claim(service, redeem)
    for _ in range(2):
        await dev.send("WebAuthn.removeVirtualAuthenticator", device)
        device = await add_virtual_key(dev)
        registration = await answer(page, flow)
        assert not await finish(service, registration)
        proof = await rec.finish_recovery(service, registration)
        assert not await rec.finish_recovery(service, registration)
        flow = await rec.finish_recovery(service, await answer(page, proof))
    assert flow == {"state": "complete"}
    async with account[1].begin() as db:
        for query in (
            "SELECT count(*) FROM login_sessions WHERE user_id=:uid",
            "SELECT count(*) FROM passkeys WHERE user_id=:uid AND name='First key'",
            "SELECT count(*) FROM mfa_factors WHERE user_id=:uid AND active_id IS NOT NULL",
        ):
            assert not await db.scalar(text(query), {"uid": uid})
        assert (
            await db.scalar(
                text("SELECT count(*) FROM passkeys WHERE user_id=:uid"), {"uid": uid}
            )
            == 2
        )
    assert events[-1] == "assisted_complete"
    login = await start_login(
        service, Login(email=f"{uid}@example.com", password=password), "", ""
    )
    assert await finish(service, await answer(page, login), login=True)


async def test_recovery_page_dispute(mfa, recovery_team, browser, monkeypatch):
    from easehr.modules.authentication import recovery as rec

    page, _, _ = browser
    service, _, password, _ = mfa
    target, hr, _ = recovery_team
    case = await rec.review(service, hr, rec.Request(**target, evidence="in_person"))
    monkeypatch.setattr(app.state, "service", service, raising=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN
    ) as client:

        async def dispatch(route):
            req = route.request
            response = await client.request(
                req.method,
                req.url,
                headers=await req.all_headers(),
                content=req.post_data_buffer,
            )
            await route.fulfill(
                status=response.status_code,
                headers=dict(response.headers),
                body=response.content,
            )

        await page.route(ORIGIN + "/**", dispatch)
        page.set_default_timeout(7000)
        await page.goto(ORIGIN + "/recovery")
        await page.select_option("#mode", "dispute")
        await page.fill("#cid", case["case_id"])
        await page.fill("#password", password.get_secret_value())
        await page.click("#submit")
        await page.get_by_text("Request cancelled.", exact=True).wait_for()
        assert not await page.input_value("#password")
