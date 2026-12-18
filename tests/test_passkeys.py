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
    assert (await finish(service, await answer(page, flow)))[
        "event"
    ] == "passkey_verified"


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
            text("SELECT bound_pair FROM login_sessions WHERE user_id=:uid"),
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
