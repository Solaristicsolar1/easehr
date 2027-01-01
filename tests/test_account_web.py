"""Exercise the exported account screen and local WebAuthn boundary."""

import base64
import json
import os
import runpy
import secrets
import shutil
import time
from pathlib import Path
from uuid import uuid4

import httpx
import pyotp
import pytest
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from playwright.async_api import async_playwright, expect
from sqlalchemy import text

from easehr.modules.authentication import recovery
from easehr.modules.authentication.passkeys import ORIGIN
from easehr.modules.authentication.sessions import COOKIE

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(
        os.getenv("EASEHR_TEST_WEB") != "1", reason="requires npm run build"
    ),
]
BASE = "/api/v1/auth/"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def server():
    path = Path(__file__).resolve().parents[1] / "scripts/serve_accounts.py"
    return runpy.run_path(str(path))["app"]


async def test_accounts_boundary(server):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server), base_url=ORIGIN
    ) as api:
        response = await api.get("/")
        assert response.headers["cache-control"] == "no-store"
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
        assert (
            "publickey-credentials-get=(self)" in response.headers["permissions-policy"]
        )
        for path in (
            "/login",
            "/preview",
            "/workforce",
            "/onboarding",
            "/openapi.json",
        ):
            assert (await api.get(path)).status_code == 404
        for path in (
            "recovery/review",
            "recovery/request",
            "onboarding/invite",
            "workforce",
            "documents/upload",
        ):
            assert (
                await api.post(BASE + path, json={}, headers={"origin": ORIGIN})
            ).status_code == 403
        for headers in (
            {},
            {"origin": "http://localhost:8000"},
            {"origin": ORIGIN, "sec-fetch-site": "cross-site"},
            {"origin": ORIGIN, "host": "localhost:8000"},
            {"origin": ORIGIN, "content-type": "text/plain"},
        ):
            assert (
                await api.post(BASE + "login", json={}, headers=headers)
            ).status_code == 403
        assert (
            await api.post(BASE + "login?code=bad", json={}, headers={"origin": ORIGIN})
        ).status_code == 403
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server, client=("192.0.2.2", 22)),
        base_url=ORIGIN,
    ) as remote:
        assert (await remote.get("/")).status_code == 403


@pytest.fixture
async def screen(server, client, mfa):
    server.state.service = mfa[0]
    errors = []
    async with (
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=server), base_url=ORIGIN
        ) as api,
        async_playwright() as runner,
    ):

        async def bridge(route):
            req = route.request
            assert req.url.startswith(ORIGIN + "/")
            api.cookies.clear()
            reply = await api.request(
                req.method,
                req.url,
                headers=await req.all_headers(),
                content=req.post_data_buffer,
            )
            await route.fulfill(
                status=reply.status_code,
                headers=dict(reply.headers),
                body=reply.content,
            )

        browser = await runner.chromium.launch(
            executable_path=shutil.which("google-chrome") or shutil.which("chromium")
        )
        page = await browser.new_page()
        page.set_default_timeout(8000)
        page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
        await page.route("**/*", bridge)
        await page.goto(ORIGIN)
        await expect(page.locator("h1")).to_have_text("Welcome back")
        yield page
        await browser.close()
        assert not errors


async def check_session(page, owner=False):
    if owner:
        await expect(
            page.get_by_role("button", name="Send company code")
        ).to_be_visible()
        await page.get_by_text("All companies").click()
    await expect(page.locator("h1")).to_have_text("Welcome to EaseHR")
    assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await page.get_by_role("button", name="Join a company").click()
    await expect(page.get_by_text("Review invitation", exact=True)).to_be_visible()
    await page.get_by_text("All companies").click()
    await page.get_by_role("button", name="Register a company").click()
    await expect(page.locator("input[name=name]")).to_be_visible()
    await page.get_by_role("link", name="Account security").click()
    await expect(page.locator("h1")).to_have_text("Account security")
    cookies = await page.context.cookies()
    assert len(cookies) == 1
    cookie = cookies[0]
    assert cookie["name"] == COOKIE and cookie["secure"] and cookie["httpOnly"]
    assert cookie["sameSite"] == "Strict"
    assert await page.evaluate(
        "!document.cookie && !localStorage.length && !sessionStorage.length"
    )
    await page.reload()
    await page.get_by_text("Sign out everywhere").click()
    await expect(page.locator("h1")).to_have_text("Welcome back")
    assert not await page.context.cookies()


@pytest.mark.parametrize("expire", [False, True])
async def test_signup_and_totp(screen, server, account, expire):
    page = screen
    email = f"{uuid4()}@example.com"
    password = secrets.token_urlsafe(24)
    inbox = []

    async def send(address, action, code, details):
        assert address == email and action == "signup"
        inbox.append(code)

    server.state.onboard = send
    if expire:
        await page.clock.install()
    await page.set_viewport_size({"width": 360, "height": 780})
    await page.emulate_media(color_scheme="dark")
    try:
        await page.get_by_text("Create a company account", exact=True).click()
        await page.fill("#email", email)
        await page.click("form .primary")
        await page.wait_for_selector("#code")
        await page.fill("#code", inbox[0].get_secret_value())
        await page.click("form .primary")
        await page.get_by_role("img", name="Private authenticator QR code").wait_for()
        assert not await page.locator("#seed").count()
        assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        await page.get_by_text("Can’t scan? Show setup key").click()
        otp = pyotp.TOTP(await page.inner_text("#seed"))
        # Exercise both clipboard outcomes without touching the host clipboard.
        await page.evaluate(
            """denied => Object.defineProperty(navigator, 'clipboard', {
                configurable: true,
                value: { writeText: async value => {
                    if (denied || value !== document.querySelector('#seed').textContent)
                        throw new Error('Unavailable');
                }}
            }) && true""",
            expire,
        )
        await page.get_by_role("button", name="Copy key").click()
        await expect(page.get_by_role("status")).to_contain_text(
            "Copy unavailable" if expire else "Copied."
        )
        await page.get_by_text("Hide key and show QR code").click()
        assert not await page.locator("#seed").count()
        if expire:
            await page.clock.fast_forward(601_000)
            await expect(page.get_by_role("status")).to_contain_text("Setup expired")
            assert not await page.locator("#password, #seed, .pairing").count()
            await expect(page.locator("#email")).to_be_visible()
            return
        await page.fill("#password", password)
        await page.fill("#code", otp.now())
        await page.click("form .primary")
        await page.get_by_text("Save your recovery kit").wait_for()
        assert not await page.locator("#uid, .codes code").count()
        await expect(
            page.get_by_role("button", name="Continue", exact=True)
        ).to_be_disabled()
        async with page.expect_download() as transfer:
            await page.get_by_text("Download recovery codes").click()
        download = await transfer.value
        assert download.suggested_filename == "EaseHR-recovery-codes.txt"
        await page.get_by_text("View codes", exact=True).click()
        codes = await page.locator(".codes code").all_text_contents()
        assert (await download.path()).read_text().splitlines()[-10:] == codes
        await download.delete()
        assert await page.locator(".codes code").count() == 10
        assert not await page.locator("#seed").count()
        assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        await page.get_by_text("Hide codes").click()
        assert not await page.locator(".codes code").count()
        await page.get_by_role("checkbox").check()
        await page.get_by_role("button", name="Continue", exact=True).click()
        await expect(page.locator("h1")).to_have_text("Welcome back")
        await page.fill("#email", email)
        await page.fill("#password", password)
        await page.fill("#code", otp.at(int(time.time()) + 30))
        await page.click("form .primary")
        await check_session(page, owner=True)
    finally:
        async with account[1].begin() as db:
            await db.execute(
                text(
                    "DELETE FROM password_credentials WHERE user_id IN (SELECT id FROM users WHERE email=:email)"
                ),
                {"email": email},
            )
            await db.execute(
                text("DELETE FROM users WHERE email=:email"), {"email": email}
            )


async def test_enroll_and_sign_in_with_key(screen, setup_key, mfa):
    page = screen
    dev = await page.context.new_cdp_session(page)
    await dev.send("WebAuthn.enable")
    await add_key(dev)
    _, uid, password, _ = mfa
    await page.get_by_text("Add a passkey").click()
    await page.fill("#email", f"{uid}@example.com")
    await page.fill("#name", "Office")
    await page.fill("#password", password.get_secret_value())
    await page.fill("#code", setup_key[0].code.get_secret_value())
    await page.click("form .primary")
    await page.get_by_text("Register key", exact=True).click()
    await page.get_by_text("Verify key", exact=True).click()
    await page.wait_for_selector("#email")
    await page.get_by_role("button", name="Authenticator", exact=True).click()
    await page.fill("#email", f"{uid}@example.com")
    await page.fill("#password", password.get_secret_value())
    await page.fill("#code", "000000")
    await page.click("form .primary")
    await page.wait_for_selector("h1:text('Use your passkey')")
    assert not await page.context.cookies()
    await page.get_by_text("Verify key", exact=True).click()
    await check_session(page)


async def add_key(dev):
    return await dev.send(
        "WebAuthn.addVirtualAuthenticator",
        {
            "options": {
                "protocol": "ctap2",
                "transport": "usb",
                "hasResidentKey": True,
                "hasUserVerification": True,
                "isUserVerified": True,
                "automaticPresenceSimulation": True,
            }
        },
    )


async def test_recover_with_two_keys(screen, mfa, recovery_team, account):
    service, uid, password, _ = mfa
    target, hr, security = recovery_team
    case = await recovery.review(
        service, hr, recovery.Request(**target, evidence="in_person")
    )
    args = {**target, "case_id": case["case_id"]}
    callback = recovery.Review(**args, evidence="verified_callback")
    assert await recovery.review(service, security, callback)
    release = recovery.Review(**args, evidence="supervised_handoff")
    assert not await recovery.review(service, hr, release)
    # Only advance the disposable test case after verifying the real hold.
    async with account[1].begin() as db:
        await db.execute(
            text(
                "UPDATE recovery_cases SET ready_at=now()-interval '1 minute' WHERE user_id=:uid"
            ),
            {"uid": uid},
        )
    handoff = await recovery.review(service, hr, release)
    await screen.get_by_text("Lost your keys?").click()
    await screen.fill("#case_id", case["case_id"])
    await screen.fill("#password", password.get_secret_value())
    await screen.fill("#code", handoff["code"])
    await screen.click("form .primary")
    dev = await screen.context.new_cdp_session(screen)
    await dev.send("WebAuthn.enable")
    for _ in range(2):
        device = await add_key(dev)
        await screen.get_by_text("Register key", exact=True).click()
        await screen.get_by_text("Verify key", exact=True).click()
        await (
            screen.locator("h1")
            .filter(has_text="Use your passkey")
            .wait_for(state="hidden")
        )
        await dev.send("WebAuthn.removeVirtualAuthenticator", device)
    await expect(screen.get_by_role("status")).to_contain_text("Passkey setup complete")
    assert not await screen.context.cookies()


async def test_dispute_before_handoff(screen, mfa, recovery_team):
    service, _, password, _ = mfa
    target, hr, _ = recovery_team
    case = await recovery.review(
        service, hr, recovery.Request(**target, evidence="in_person")
    )
    await screen.get_by_text("Lost your keys?").click()
    await screen.get_by_text("I didn’t request recovery").click()
    await screen.fill("#case_id", case["case_id"])
    await screen.fill("#password", password.get_secret_value())
    await screen.click("form .primary")
    await expect(screen.get_by_role("status")).to_have_text("Recovery cancelled.")
    assert not await screen.context.cookies()


async def test_contract_reminder_queue(
    screen, server, client, workforce, companies, account
):
    import asyncio
    from datetime import UTC, datetime, timedelta

    from easehr.modules.organisations.supervisor import route_contract, supervisor

    org, blue, _, member = companies
    tokens = workforce[-1]
    today = datetime.now(UTC).date()
    runtime = account[2]

    async def headers(role):
        cookie = {"cookie": f"{COOKIE}={tokens[role]}"}
        reply = await client.post("/sessions", json={}, headers=cookie)
        sid = next(row["id"] for row in reply.json()["sessions"] if row["current"])
        return {**cookie, "origin": ORIGIN, "x-easehr-session": sid}

    async def record(version, days):
        end = (today + timedelta(days=days)).isoformat() if days is not None else None
        response = await client.post(
            "/agreements",
            headers=await headers("hr"),
            json={
                "operation": {
                    "action": "record",
                    "version": version,
                    "organisation_id": str(org),
                    "member_id": str(member),
                    "starts_on": (today - timedelta(days=60)).isoformat(),
                    "ends_on": end,
                    "relationship": "contractor",
                    "term": "fixed" if end else "open",
                }
            },
        )
        assert response.status_code == 200

    for days, stage in [
        (31, "waiting"),
        (30, "upcoming"),
        (0, "upcoming"),
        (-1, "overdue"),
    ]:
        assert await supervisor.ainvoke({"days_left": days}) == {"destination": stage}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server), base_url=ORIGIN
    ) as api:

        async def queue(role, company=org):
            return await api.post(
                "/api/v1/companies/contract-queue",
                headers=await headers(role),
                json={"organisation_id": str(company)},
            )

        async def briefing(role, company=org):
            return await api.post(
                "/api/v1/companies/agent-activity",
                headers=await headers(role),
                json={"organisation_id": str(company), "action": "briefing"},
            )

        await record(0, 31)
        assert not await route_contract(runtime)
        await record(1, 30)
        assert (await briefing("hr")).json()["contracts"] == {
            "overdue": 0,
            "upcoming": 0,
        }
        assert sorted(
            await asyncio.gather(route_contract(runtime), route_contract(runtime))
        ) == [False, True]
        assert (await queue("owner")).json()["items"] == []
        assert (await briefing("owner")).json()["contracts"] == {"overdue": 0}
        assert (await briefing("hr")).json()["contracts"] == {
            "overdue": 0,
            "upcoming": 1,
        }
        assert (await briefing("hr", blue)).status_code == 403
        assert (await queue("hr")).json()["items"][0]["stage"] == "upcoming"
        for role in ("self", "manager", "weak", "security"):
            assert (await queue(role)).status_code == 403
        assert (await queue("hr", blue)).status_code == 403
        await record(2, -1)
        async with runtime() as interrupted:
            assert await interrupted.scalar(
                text("SELECT ticket FROM public.next_contract()")
            )
            assert not await route_contract(runtime)
            await interrupted.rollback()
        assert await route_contract(runtime)
        assert not await route_contract(runtime)
        assert (await queue("owner")).json()["items"][0]["stage"] == "overdue"
        assert (await briefing("owner")).json()["contracts"] == {"overdue": 1}
        await screen.context.add_cookies(
            [
                {
                    "name": COOKIE,
                    "value": tokens["hr"],
                    "url": "https://localhost/",
                    "secure": True,
                    "httpOnly": True,
                    "sameSite": "Strict",
                }
            ]
        )
        await screen.set_viewport_size({"width": 390, "height": 844})
        await screen.goto(ORIGIN + "/companies")
        await screen.get_by_role("button", name="Green Farm", exact=False).click()
        reminder = screen.get_by_role("button", name="View agreement", exact=False)
        await expect(reminder).to_contain_text("Overdue")
        assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
        await reminder.click()
        await expect(
            screen.get_by_role("heading", name="Ada · Agreement history")
        ).to_be_visible()
        await record(3, None)
        assert (await briefing("hr")).json()["contracts"] == {
            "overdue": 0,
            "upcoming": 0,
        }
        assert (await queue("hr")).json()["items"] == []
        assert (await queue("owner")).json()["items"] == []
        assert (await workforce[0]("self")).json()["state"] == "active"


async def test_workspace_landing(screen, workforce, companies):
    for role in ("owner", "hr"):
        await screen.context.add_cookies(
            [
                {
                    "name": COOKIE,
                    "value": workforce[-1][role],
                    "url": "https://localhost/",
                    "secure": True,
                    "httpOnly": True,
                    "sameSite": "Strict",
                }
            ]
        )
        await screen.goto(ORIGIN + "/")
        if role == "hr":
            await expect(screen.locator("h1").first).to_have_text("Green Farm")
            await screen.get_by_text("All companies").click()
        else:
            await expect(
                screen.get_by_role("button", name="Blue School")
            ).to_be_visible()
        await expect(screen.get_by_role("button", name="Green Farm")).to_be_visible()
        if role == "hr":
            assert not await screen.get_by_role("button", name="Red Club").count()
        await screen.get_by_role("button", name="Register a company").click()
        await expect(screen.get_by_text("Send company code")).to_be_visible()


async def test_attendance_dashboard(screen, workforce, companies, attendance_keys):
    async def open_setup(role):
        await screen.context.add_cookies(
            [
                {
                    "name": COOKIE,
                    "value": workforce[-1][role],
                    "url": "https://localhost/",
                    "secure": True,
                    "httpOnly": True,
                    "sameSite": "Strict",
                }
            ]
        )
        await screen.goto(ORIGIN + "/companies")
        await screen.get_by_role("button", name="Green Farm", exact=False).click()
        await screen.get_by_role("button", name="View attendance setup").click()

    await screen.set_viewport_size({"width": 390, "height": 844})
    await open_setup("owner")
    await screen.get_by_label("New policy").select_option("required")
    await screen.get_by_role("button", name="Set attendance to required").click()
    await expect(screen.get_by_text("Company policy saved.")).to_be_visible()
    await open_setup("hr")
    await screen.get_by_label("Employee record", exact=False).select_option(
        str(companies[-1])
    )
    await screen.get_by_label("Work arrangement").select_option("remote")
    await screen.get_by_role("button", name="Save arrangement").click()
    await expect(screen.get_by_text("Work arrangement saved.")).to_be_visible()
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await open_setup("self")
    await expect(screen.get_by_text("Current arrangement · Remote")).to_be_visible()
    await expect(screen.get_by_label("Work arrangement")).to_have_count(0)

    async def check_key():
        await screen.get_by_text("Attendance key", exact=True).click()
        await screen.get_by_role("button", name="Check key status").click()

    await check_key()
    await screen.get_by_role(
        "button", name="Request approval for this sign-in key"
    ).click()
    reference = (
        await screen.get_by_text("Show HR this reference")
        .locator("strong")
        .inner_text()
    )
    await open_setup("hr")
    await screen.get_by_label("Employee record", exact=False).select_option(
        str(companies[-1])
    )
    await expect(screen.get_by_text("Current arrangement · Remote")).to_be_visible()
    await check_key()
    await screen.get_by_label("Employee’s 12-character reference").fill(reference)
    await screen.get_by_role("button", name="Approve attendance key").click()
    await expect(screen.get_by_text("Attendance key · Approved")).to_be_visible()
    await open_setup("spare")
    await check_key()
    await expect(
        screen.get_by_text("You signed in with a different key.")
    ).to_be_visible()
    await screen.get_by_role("button", name="Revoke attendance key").click()
    await screen.get_by_role("button", name="Confirm revocation").click()
    await expect(screen.get_by_text("Attendance key · Revoked")).to_be_visible()
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")


async def test_location_group_dashboard(screen, workforce, locations):
    assert (
        await locations(
            "create",
            code="IKJ",
            name="Ikeja",
            zone="Africa/Lagos",
            kind="branch",
            address="",
            parent_code=None,
        )
    ).status_code == 200
    await screen.context.add_cookies(
        [
            {
                "name": COOKIE,
                "value": workforce[-1]["owner"],
                "url": "https://localhost/",
                "secure": True,
                "httpOnly": True,
                "sameSite": "Strict",
            }
        ]
    )
    await screen.set_viewport_size({"width": 390, "height": 844})
    await screen.goto(ORIGIN + "/companies")
    await screen.get_by_role("button", name="Green Farm", exact=False).click()
    await screen.get_by_label("Group code").fill("west")
    await screen.get_by_role("button", name="Open or start group").click()
    codes = screen.get_by_label("Site codes")
    await codes.fill("IKJ,IKJ")
    preview = screen.get_by_role("button", name="Preview group")
    save = screen.get_by_role("button", name="Save group WEST")
    await preview.click()
    await expect(screen.get_by_text("2 checked · 2 with issues")).to_be_visible()
    await expect(save).to_have_count(0)
    await codes.fill("IKJ")
    await preview.click()
    await expect(save).to_be_visible()
    await codes.fill("ABC")
    await expect(save).to_have_count(0)
    await codes.fill("IKJ")
    await preview.click()
    await save.click()
    await expect(screen.get_by_text("Group saved.")).to_be_visible()
    await screen.get_by_label("Location task").select_option("import")
    await screen.get_by_label("Location CSV", exact=True).fill(
        "code,name,kind,zone,parent_code\nIKJ,Ikeja,branch,UTC,\nAPA,Apapa,warehouse,UTC,"
    )
    await screen.get_by_role("button", name="Check CSV").click()
    await expect(
        screen.get_by_text("2 checked · 1 with issues · No locations saved")
    ).to_be_visible()
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")


async def test_site_access_dashboard(screen, workforce, locations, companies, account):
    from datetime import UTC, datetime, timedelta

    assert (
        await locations(
            "create",
            code="IKJ",
            name="Ikeja",
            zone="Africa/Lagos",
            kind="branch",
            address="",
            parent_code=None,
        )
    ).status_code == 200
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE memberships SET manager_id=:manager WHERE id=:member"),
            {"manager": workforce[1], "member": companies[-1]},
        )
    await screen.set_viewport_size({"width": 390, "height": 844})

    async def open_sites(role):
        await screen.context.add_cookies(
            [
                {
                    "name": COOKIE,
                    "value": workforce[-1][role],
                    "url": "https://localhost/",
                    "secure": True,
                    "httpOnly": True,
                    "sameSite": "Strict",
                }
            ]
        )
        await screen.goto(ORIGIN + "/companies")
        await screen.get_by_role("button", name="Green Farm", exact=False).click()
        if role != "self":
            label = {
                "owner": "Branch manager",
                "hr": "Employee for site access",
                "manager": "Review site access for",
            }[role]
            await screen.get_by_label(label).select_option(
                workforce[1] if role == "owner" else str(companies[-1])
            )
        await screen.get_by_role("button", name="View site permissions").click()

    for role in ("owner", "hr"):
        await open_sites(role)
        await screen.get_by_label("Permission site code").fill("ikj")
        await screen.get_by_role("button", name="Verify site").click()
        await screen.get_by_label("Last day of access").fill(
            (datetime.now(UTC).date() + timedelta(days=4)).isoformat()
        )
        await screen.get_by_role("button", name="Save permission for IKJ").click()
        await expect(screen.get_by_text("Site permission saved.")).to_be_visible()
        assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    for role in ("self", "manager"):
        await open_sites(role)
        await expect(screen.get_by_text("Ikeja · IKJ", exact=True)).to_be_visible()
        await expect(screen.get_by_role("button", name="Remove IKJ")).to_have_count(0)
    await open_sites("owner")
    await screen.get_by_role("button", name="Remove IKJ").click()
    await screen.get_by_role("button", name="Confirm removal of IKJ").click()
    await expect(screen.get_by_text("Site permission removed.")).to_be_visible()
    await open_sites("manager")
    await expect(
        screen.get_by_text("No current shared site permissions.")
    ).to_be_visible()


async def test_geofence_dashboard(screen, workforce, locations):
    assert (
        await locations(
            "create",
            code="IKJ",
            name="Ikeja",
            zone="Africa/Lagos",
            kind="branch",
            address="",
            parent_code=None,
        )
    ).status_code == 200
    await screen.context.add_cookies(
        [
            {
                "name": COOKIE,
                "value": workforce[-1]["owner"],
                "url": "https://localhost/",
                "secure": True,
                "httpOnly": True,
                "sameSite": "Strict",
            }
        ]
    )
    await screen.set_viewport_size({"width": 390, "height": 844})
    await screen.goto(ORIGIN + "/companies")
    await screen.get_by_role("button", name="Green Farm", exact=False).click()
    await screen.get_by_role("button", name="Load geofence settings").click()
    await screen.get_by_label("Company geofencing").select_option("yes")
    await screen.get_by_label("Radius in metres").fill("200")
    await screen.get_by_role("button", name="Save company defaults").click()
    await expect(screen.get_by_text("Geofence settings saved.")).to_be_visible()
    task = screen.get_by_label("Geofence task")
    await task.select_option("site")
    await screen.get_by_label("Boundary site code").fill("ikj")
    await screen.get_by_role("button", name="Load site boundary").click()
    await screen.get_by_label("Latitude").fill("0")
    await screen.get_by_label("Longitude").fill("0")
    await screen.get_by_label("Radius in metres").fill("50")
    await screen.get_by_role("button", name="Save site boundary").click()
    await expect(screen.get_by_text("Geofence settings saved.")).to_be_visible()
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await task.select_option("test")
    requests = []
    screen.on("request", lambda req: requests.append(req.method))
    await screen.get_by_label("Latitude").fill("0")
    await screen.get_by_label("Longitude").fill("0.001")
    await screen.get_by_label("Reported GPS error").fill("5")
    await screen.get_by_role("button", name="Test point").click()
    await expect(screen.get_by_text("Outside all boundaries.")).to_be_visible()
    await screen.get_by_label("Longitude").fill("0")
    await screen.get_by_role("button", name="Test point").click()
    await expect(screen.get_by_text("Inside · Ikeja (IKJ)")).to_be_visible()
    assert not requests


async def test_schedule_dashboard(screen, workforce, companies, locations):
    from datetime import UTC, datetime, timedelta

    first = (datetime.now(UTC).date() + timedelta(days=2)).isoformat()

    async def open_week(role):
        await screen.context.add_cookies(
            [
                {
                    "name": COOKIE,
                    "value": workforce[-1][role],
                    "url": "https://localhost/",
                    "secure": True,
                    "httpOnly": True,
                    "sameSite": "Strict",
                }
            ]
        )
        await screen.goto(ORIGIN + "/companies")
        await screen.get_by_role("button", name="Green Farm", exact=False).click()
        if role == "hr":
            await screen.get_by_label("Employee schedule").select_option(
                str(companies[-1])
            )
        await screen.get_by_label("Seven days starting").fill(first)
        await screen.get_by_role("button", name="View schedule").click()

    await screen.set_viewport_size({"width": 390, "height": 844})
    await open_week("hr")
    await screen.get_by_role("button", name="Plan " + first).click()
    await screen.get_by_label("Shift time zone").fill("Africa/Lagos")
    await screen.get_by_label("Start time", exact=True).fill("22:00")
    await screen.get_by_label("End time", exact=True).fill("06:00")
    await screen.get_by_role("button", name="Save shift plan").click()
    await expect(screen.get_by_text("Shift plan saved.")).to_be_visible()
    await open_week("self")
    await expect(screen.get_by_text("22:00–06:00 (+1 day) · 480 min")).to_be_visible()
    await expect(screen.get_by_role("button", name="Plan " + first)).to_have_count(0)
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")


async def test_recurring_dashboard(screen, workforce, companies, locations):
    from datetime import UTC, datetime, timedelta

    def day(offset):
        return (datetime.now(UTC).date() + timedelta(days=offset)).isoformat()

    await screen.context.add_cookies(
        [
            {
                "name": COOKIE,
                "value": workforce[-1]["hr"],
                "url": "https://localhost/",
                "secure": True,
                "httpOnly": True,
                "sameSite": "Strict",
            }
        ]
    )
    await screen.set_viewport_size({"width": 390, "height": 844})
    await screen.goto(ORIGIN + "/companies")
    await screen.get_by_role("button", name="Green Farm", exact=False).click()
    await screen.get_by_text("Company holidays", exact=True).click()
    await screen.get_by_label("Holiday date").fill(day(9))
    await screen.get_by_role("button", name="Check holiday").click()
    await screen.get_by_role("button", name="Set company holiday").click()
    await expect(
        screen.get_by_text("Company calendar updated.", exact=False)
    ).to_be_visible()
    await screen.get_by_label("Employee schedule").select_option(str(companies[-1]))
    await screen.get_by_label("Seven days starting").fill(day(2))
    await screen.get_by_role("button", name="View schedule").click()
    await screen.get_by_role("button", name="Plan " + day(2)).click()
    await screen.get_by_label("Shift time zone").fill("UTC")
    await screen.get_by_label("Repeat weekly").select_option("3")
    preview = screen.get_by_role("button", name="Preview schedule")
    await preview.click()
    await expect(screen.get_by_text(day(9) + " · Skip holiday")).to_be_visible()
    publish = screen.get_by_role("button", name="Publish 2 dates")
    await expect(publish).to_be_visible()
    await screen.get_by_label("End time", exact=True).fill("16:00")
    await expect(publish).to_have_count(0)
    await preview.click()
    await publish.click()
    await expect(screen.get_by_text("Published 2 dates.", exact=False)).to_be_visible()
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")


async def test_official_duty_dashboard(screen, workforce, companies):
    from datetime import UTC, datetime, timedelta

    day = (datetime.now(UTC).date() + timedelta(days=2)).isoformat()

    async def open_duties(role):
        await screen.context.add_cookies(
            [
                {
                    "name": COOKIE,
                    "value": workforce[-1][role],
                    "url": "https://localhost/",
                    "secure": True,
                    "httpOnly": True,
                    "sameSite": "Strict",
                }
            ]
        )
        await screen.goto(ORIGIN + "/companies")
        await screen.get_by_role("button", name="Green Farm", exact=False).click()
        if role == "hr":
            await screen.get_by_label("Duty employee").select_option(str(companies[-1]))
        await screen.get_by_role("button", name="View duties").click()

    await screen.set_viewport_size({"width": 390, "height": 844})
    await open_duties("self")
    await screen.get_by_role("button", name="New duty request").click()
    await screen.get_by_label("Duty start date").fill(day)
    await screen.get_by_label("Duty end date").fill(day)
    await screen.get_by_label("Duty start time").fill("09:00")
    await screen.get_by_label("Duty end time").fill("11:00")
    await screen.get_by_label("Duty time zone").fill("Africa/Lagos")
    await screen.get_by_role("button", name="Send for HR review").click()
    await expect(screen.get_by_text("Training · Awaiting HR")).to_be_visible()
    await expect(screen.get_by_role("button", name="Approve duty")).to_have_count(0)
    await open_duties("hr")
    await screen.get_by_role("button", name="Approve duty").click()
    await screen.get_by_role("button", name="Confirm approve").click()
    await expect(screen.get_by_text("Training · Approved")).to_be_visible()
    await open_duties("self")
    await expect(screen.get_by_text("Attendance remains unverified.")).to_be_visible()
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")


async def test_partial_leave_dashboard(
    screen, workforce, companies, client, locations, schedule_api, account
):
    from datetime import UTC, datetime, timedelta

    year = datetime.now(UTC).year + 1
    first = (datetime(year, 1, 12, tzinfo=UTC) + timedelta(days=1)).date().isoformat()
    org = companies[0]
    change, manager, job, _, tokens = workforce
    assert (
        await change("hr", "assign", position_id=job, manager_id=manager, version=1)
    ).status_code == 200
    policy = {
        "organisation_id": str(org),
        "action": "configure",
        "year": year,
        "annual": 4,
        "parental": 0,
        "sick": 0,
        "weekdays": [1, 2, 3, 4, 5, 6, 7],
        "holidays": [],
        "version": 0,
    }
    assert (
        await client.post(
            "/leave", json=policy, headers={"cookie": f"{COOKIE}={tokens['owner']}"}
        )
    ).status_code == 200
    try:
        base = {"member_id": str(companies[-1]), "first": first}
        epoch = (await schedule_api("hr", **base)).json()["epoch"]
        assert (
            await schedule_api(
                "hr",
                "plan",
                **base,
                day=first,
                version=0,
                epoch=epoch,
                start="08:00",
                end="16:00",
                zone="UTC",
                kind="remote",
            )
        ).status_code == 200

        async def open_partial(role):
            await screen.context.add_cookies(
                [
                    {
                        "name": COOKIE,
                        "value": tokens[role],
                        "url": "https://localhost/",
                        "secure": True,
                        "httpOnly": True,
                        "sameSite": "Strict",
                    }
                ]
            )
            await screen.goto(ORIGIN + "/companies")
            await screen.get_by_role("button", name="Green Farm", exact=False).click()
            await screen.get_by_label("Year").select_option(str(year))
            await screen.get_by_text("Partial-day leave", exact=True).click()
            await screen.get_by_role("button", name="View partial leave").click()

        await screen.set_viewport_size({"width": 390, "height": 844})
        await open_partial("self")
        assert await screen.get_by_role("region", name="Team calendar").count() == 0
        await screen.get_by_label("Shift start date").fill(first)
        await screen.get_by_role("button", name="Check shift").click()
        await screen.get_by_label("Time off starts").fill("12:00")
        await screen.get_by_label("Time off ends").fill("14:00")
        await screen.get_by_role("button", name="Request partial leave").click()
        await expect(screen.get_by_text("120 of 480 min · pending")).to_be_visible()
        await expect(
            screen.get_by_text("3.75 annual leave days available")
        ).to_be_visible()
        await open_partial("manager")
        await screen.get_by_role("button", name="Approve partial leave").click()
        await screen.get_by_role("button", name="Confirm approval", exact=True).click()
        await expect(screen.get_by_text("120 of 480 min · approved")).to_be_visible()
        await screen.emulate_media(color_scheme="dark")
        calendar = screen.get_by_role("region", name="Team calendar")
        await calendar.get_by_label("Week starting (UTC)").fill(first)
        await calendar.get_by_role("button", name="View week").click()
        await expect(calendar.get_by_text("On leave", exact=True)).to_be_visible()
        await expect(calendar.get_by_text("Remote", exact=True)).to_have_count(2)
        await calendar.locator(".calendarDays button").nth(1).click()
        await expect(calendar.get_by_text("No visible plan")).to_be_visible()
        await calendar.get_by_label("Week starting (UTC)").fill(f"{year}-02-01")
        await expect(calendar.get_by_text("No visible plan")).to_have_count(0)
        assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    finally:
        async with account[1].begin() as db:
            await db.execute(
                text("DELETE FROM partial_leave_requests WHERE organisation_id=:org"),
                {"org": org},
            )
            await db.execute(
                text("DELETE FROM leave_policies WHERE organisation_id=:org"),
                {"org": org},
            )


@pytest.fixture
async def clock_user(
    screen, attendance_keys, companies, account, schedule_api, locations, request
):
    import json
    from datetime import UTC, datetime, timedelta

    from webauthn import (
        generate_registration_options,
        options_to_json,
        verify_registration_response,
    )

    post = schedule_api
    uid, owner, *_ = account
    member = companies[-1]
    dev = await screen.context.new_cdp_session(screen)
    await dev.send("WebAuthn.enable")
    await add_key(dev)
    opts = generate_registration_options(
        rp_id="localhost", rp_name="EaseHR", user_name="Ada", user_id=uid.bytes
    )
    credential = await screen.evaluate(
        """async options=>(await navigator.credentials.create({
        publicKey:PublicKeyCredential.parseCreationOptionsFromJSON(options)})).toJSON()""",
        json.loads(options_to_json(opts)),
    )
    verified = verify_registration_response(
        credential=credential,
        expected_challenge=opts.challenge,
        expected_rp_id="localhost",
        expected_origin=ORIGIN,
    )
    async with owner.begin() as db:
        await db.execute(
            text("UPDATE passkeys SET credential_id=:id,public_key=:pk WHERE id=:k"),
            {
                "id": verified.credential_id,
                "pk": verified.credential_public_key,
                "k": attendance_keys[0],
            },
        )
    assert (
        await post("owner", "policy", "attendance", version=0, choice="required")
    ).status_code == 200
    onsite = getattr(request, "param", "remote") == "onsite"
    site = {}
    if onsite:
        assert (
            await locations(
                "create",
                code="HQ",
                name="Office",
                kind="branch",
                zone="UTC",
                address="",
                parent_code=None,
            )
        ).status_code == 200
        site = {"site": "HQ", "site_version": 1}
        check = (
            await post("hr", "check", "site-access", member_id=str(member), site="HQ")
        ).json()
        assert (
            await post(
                "hr",
                "grant",
                "site-access",
                member_id=str(member),
                version=0,
                epoch=check["epoch"],
                until=(datetime.now(UTC).date() + timedelta(days=2)).isoformat(),
                **site,
            )
        ).status_code == 200
        assert (
            await post(
                "owner",
                "defaults",
                "geofences",
                version=0,
                enabled=True,
                radius=100,
                accuracy=20,
            )
        ).status_code == 200
        assert (
            await post(
                "owner",
                "boundary",
                "geofences",
                version=1,
                latitude=6.5,
                longitude=3.5,
                **site,
            )
        ).status_code == 200
    assert (
        await post(
            "hr",
            "assign",
            "attendance",
            member_id=str(member),
            version=1,
            revision=0,
            choice="onsite" if onsite else "remote",
            **site,
        )
    ).status_code == 200
    pending = (await post("self", "request", "attendance-keys", version=0)).json()
    assert (
        await post(
            "hr",
            "approve",
            "attendance-keys",
            member_id=str(member),
            version=1,
            reference=pending["reference"],
        )
    ).status_code == 200
    assert (await post("self", "view", "clock")).status_code == 403
    async with owner.begin() as db:
        await db.execute(
            text("""INSERT INTO schedule_events(organisation_id,member_id,day,version,epoch,kind,zone,begins,finishes,actor,site,grant_version)
        SELECT organisation_id,id,(now() AT TIME ZONE 'UTC')::date,1,site_epoch,:kind,'UTC',now()-interval '1 minute',now()+interval '1 hour',user_id,:site,:grant
        FROM memberships WHERE id=:member"""),
            {
                "member": member,
                "kind": "onsite" if onsite else "remote",
                "site": site.get("site"),
                "grant": 1 if onsite else None,
            },
        )
    return post


@pytest.mark.parametrize("clock_user", ["onsite"], indirect=True)
async def test_clock_proof(screen, clock_user, account, companies):
    import asyncio

    async def call(action="view", **fields):
        return await clock_user("self", action, "clock", **fields)

    async def signed(direction="in"):
        response = await call("start", direction=direction)
        assert response.status_code == 200, response.text
        credential = await screen.evaluate(
            """async options=>(await navigator.credentials.get({
            publicKey:PublicKeyCredential.parseRequestOptionsFromJSON(options)})).toJSON()""",
            response.json()["options"],
        )
        return {"direction": direction, "credential": credential}

    assert (await clock_user("spare", "view", "clock")).status_code == 403
    assert (await call(organisation_id=str(companies[1]))).status_code == 403
    assert (await call(member_id=str(companies[-1]))).status_code == 400
    assert (await call()).json() == {
        "direction": "in",
        "kind": "onsite",
        "fence": True,
        "last": None,
    }
    inside = {"latitude": 6.5, "longitude": 3.5, "error": 5}
    proof = await signed()
    assert (await call("finish", **(proof | {"direction": "out"}))).status_code == 403
    assert (await call("finish", **proof, simulation=inside)).status_code == 403
    for point in [
        None,
        inside | {"error": 40},
        inside | {"latitude": 6.6},
        inside | {"latitude": 6.50088},
    ]:
        assert (
            await call("finish", **await signed(), simulation=point)
        ).status_code == 403
    proof = await signed()
    a, b = await asyncio.gather(
        *(call("finish", **proof, simulation=inside) for _ in range(2))
    )
    assert sorted([a.status_code, b.status_code]) == [200, 403]
    assert (await call("start", direction="in")).status_code == 403
    assert (await call("finish", **proof, simulation=inside)).status_code == 403
    assert (await call()).json()["direction"] == "out"
    async with account[1].begin() as db:
        await db.execute(
            text("UPDATE schedule_events SET finishes=now() WHERE member_id=:id"),
            {"id": companies[-1]},
        )
        context = await db.scalar(
            text("SELECT context FROM clock_events WHERE member_id=:id"),
            {"id": companies[-1]},
        )
        assert context["fence"] and "latitude" not in str(context)
    assert (await call("finish", **await signed("out"))).json()["recorded"] == "out"
    events = (await call("history")).json()["events"]
    assert [e["direction"] for e in events] == ["out", "in"]
    assert all(set(e) == {"direction", "at"} for e in events)
    assert (await clock_user("hr", "history", "clock")).status_code == 403
    assert (await call("history", organisation_id=str(companies[1]))).status_code == 403


async def test_remote_clock_dashboard(screen, clock_user, workforce):
    await screen.context.add_cookies(
        [
            {
                "name": COOKIE,
                "value": workforce[-1]["self"],
                "url": "https://localhost/",
                "secure": True,
                "httpOnly": True,
                "sameSite": "Strict",
            }
        ]
    )
    await screen.set_viewport_size({"width": 390, "height": 844})
    await screen.emulate_media(color_scheme="dark")
    await screen.goto(ORIGIN + "/companies")
    await screen.get_by_role("button", name="Green Farm", exact=False).click()
    await screen.get_by_role("button", name="View attendance setup").click()
    for action in ["in", "out"]:
        await screen.get_by_role("button", name="Check work clock").click()
        await screen.get_by_role("button", name=f"Clock {action} with passkey").click()
        await expect(
            screen.get_by_text(f"Clocked {action} at ", exact=False)
        ).to_be_visible()
        assert await screen.get_by_label("Test latitude").count() == 0
        assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")

    await screen.get_by_role("button", name="My recent clock records").click()
    records = screen.get_by_role("list", name="Last ten clock records").locator("li")
    await expect(records).to_have_count(2)
    await expect(records.first).to_contain_text("Clock out")


async def test_clock_rechecks(screen, clock_user, account, companies, mfa):
    org, _, _, member = companies

    async def start():
        data = (await clock_user("self", "start", "clock", direction="in")).json()
        return await screen.evaluate(
            """async options=>(await navigator.credentials.get({
            publicKey:PublicKeyCredential.parseRequestOptionsFromJSON(options)})).toJSON()""",
            data["options"],
        )

    async def submit(proof):
        return await clock_user(
            "self", "finish", "clock", direction="in", credential=proof
        )

    proof = await start()
    async with account[1].begin() as db:
        await db.execute(
            text(
                """UPDATE login_sessions SET clock_proof=jsonb_set(clock_proof,'{expires}',to_jsonb(now()-interval '1 minute')) WHERE user_id=:uid"""
            ),
            {"uid": account[0]},
        )
    assert (await submit(proof)).status_code == 403
    proof = await start()
    assert (await submit({})).status_code == 403
    assert (await submit(proof)).status_code == 403
    proof = await start()
    async with account[1].begin() as db:
        await db.execute(
            text("""INSERT INTO official_duties(organisation_id,member_id,epoch,kind,arrangement,evidence,begins,finishes,zone,requester,state,decided_by,decided_at)
            SELECT organisation_id,id,site_epoch,'training','offsite','register',now()-interval '1 minute',now()+interval '1 hour','UTC',user_id,'approved',gen_random_uuid(),now()
            FROM memberships WHERE id=:id"""),
            {"id": member},
        )
    assert (await submit(proof)).status_code == 403
    assert (await clock_user("self", "view", "clock")).json() == {
        "kind": "duty",
        "fence": False,
        "direction": "in",
        "last": None,
    }
    proof = await start()
    assert (
        await clock_user(
            "hr", "revoke", "attendance-keys", member_id=str(member), version=2
        )
    ).status_code == 200
    assert (await submit(proof)).status_code == 403
    async with account[1].begin() as db:
        assert not await db.scalar(
            text("SELECT count(*) FROM clock_events WHERE organisation_id=:org"),
            {"org": org},
        )
    for factory in (*account[2:], mfa[0].sessions):
        async with factory.begin() as db:
            assert not await db.scalar(
                text(
                    "SELECT has_table_privilege(current_user,'clock_events','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')"
                )
            )


@pytest.fixture
def rehearsal(tmp_path):
    """Only explicitly selected fictional UI regions can enter the offline replay."""
    directory = Path(os.environ.get("EASEHR_TEST_REPLAY_DIR", tmp_path))
    assert directory.is_absolute()
    images = {}

    async def capture(name, region):
        assert not await region.locator(
            "input[name=code], input[type=password]"
        ).count()
        image = await region.screenshot(animations="disabled")
        images[name] = base64.b64encode(image).decode("ascii")

    async def finish(browser):
        template = Environment(
            loader=FileSystemLoader(Path(__file__).parent),
            autoescape=True,
            undefined=StrictUndefined,
        ).get_template("recruitment_replay.html")
        html = template.render(images=images)
        replay = await browser.new_page(viewport={"width": 390, "height": 844})
        await replay.route("**/*", lambda route: route.abort())
        await replay.set_content(html)
        await expect(replay.locator("figure img")).to_have_count(10)
        assert await replay.evaluate(
            "Array.from(document.images).every(image => image.naturalWidth > 0)"
        )
        assert await replay.evaluate("document.documentElement.scrollWidth<=innerWidth")
        await replay.get_by_text("Next step", exact=False).first.click()
        await expect(replay).to_have_url("about:blank#step-2")
        await replay.get_by_text("Start again").click()
        await expect(replay).to_have_url("about:blank#step-1")
        await replay.close()
        with (directory / "recruitment.html").open("x", encoding="utf-8") as output:
            output.write(html)

    return capture, finish


async def test_vacancy_preview(
    rehearsal,
    screen,
    workforce,
    draft_provider,
    companies,
    vacancy_review,
    server,
    monkeypatch,
    account,
    schedule_api,
    practice_cv,
):
    from datetime import UTC, datetime, timedelta

    capture_step, finish = rehearsal
    monkeypatch.setattr(server.state, "document_key", vacancy_review[1], raising=False)

    async def open_company(role):
        await screen.context.add_cookies(
            [
                {
                    "name": COOKIE,
                    "value": workforce[-1][role],
                    "url": "https://localhost/",
                    "secure": True,
                    "httpOnly": True,
                    "sameSite": "Strict",
                }
            ]
        )
        await screen.goto(ORIGIN + "/companies")
        await screen.get_by_role("button", name="Green Farm", exact=False).click()
        await expect(screen.get_by_role("button", name="All companies")).to_be_visible()

    panel = screen.get_by_role("region", name="Vacancy drafting")
    await open_company("self")
    await expect(panel).to_have_count(0)
    await screen.set_viewport_size({"width": 390, "height": 844})
    await screen.emulate_media(color_scheme="dark")
    await open_company("hr")
    await panel.get_by_role("button", name="Use example").click()
    await panel.get_by_role("checkbox").check()
    await panel.get_by_role("combobox").select_option("groq")
    await expect(panel.get_by_role("checkbox")).not_to_be_checked()
    await expect(panel.get_by_text("sent to Groq.", exact=False)).to_be_visible()
    await panel.get_by_role("combobox").select_option("gemini")
    generate = panel.get_by_role("button", name="Generate draft")
    await expect(generate).to_be_disabled()
    await panel.get_by_role("checkbox").check()
    await generate.click()
    await expect(panel.get_by_role("heading", name="Python developer")).to_be_visible()
    await expect(panel.get_by_text("What is the closing date?")).to_be_visible()
    timeline = panel.get_by_role("region", name="Agent run")
    await expect(timeline.locator('[data-state="Done"]')).to_have_count(4)
    await expect(timeline.get_by_text("draft_vacancy")).to_be_visible()
    assert await timeline.evaluate("(el) => el.scrollWidth <= el.clientWidth")
    assert len(draft_provider) == 1
    await capture_step("draft", panel.get_by_role("article"))
    queue = screen.get_by_role("region", name="Vacancy reviews")
    await queue.get_by_text("Edit generated draft").click()
    await expect(queue.get_by_label("Job title")).to_have_value("Python developer")
    await queue.get_by_label("Work location", exact=False).fill("Lagos")
    await queue.get_by_label("Engagement type").select_option("permanent")
    await queue.get_by_label("Work arrangement").select_option("remote")
    await queue.get_by_label("Closing date", exact=False).fill(
        str(datetime.now(UTC).date() + timedelta(days=20))
    )
    await queue.get_by_role("checkbox").check()
    await queue.get_by_text("Submit vacancy").click()
    await expect(queue.get_by_text("Awaiting approval", exact=True)).to_be_visible()
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await open_company("owner")
    await queue.get_by_text("Open reviews").click()
    await queue.get_by_text("Review versions").click()
    await expect(queue).to_contain_text("Maintain APIs.")
    await expect(queue).not_to_contain_text("What is the closing date?")
    await queue.get_by_text("Approve privately", exact=True).click()
    await queue.get_by_text("Confirm decision").click()
    await expect(queue.get_by_text("Approved privately", exact=True)).to_be_visible()
    await capture_step("owner", queue.get_by_role("article"))
    monkeypatch.setenv("EASEHR_APPLICATION_KEY", secrets.token_hex(32))
    await queue.get_by_text("Publish to careers", exact=True).click()
    from easehr.modules.organisations import documents

    async def scan(pdf):
        return pdf == practice_cv

    monkeypatch.setattr(documents, "scan", scan)
    assert (
        await schedule_api(
            "owner",
            "configure",
            "file-access",
            version=0,
            cvs=True,
            policies=False,
            policy_search=False,
            photos=False,
            directory_photos=False,
        )
    ).status_code == 200
    await queue.get_by_label("Application settings").select_option("optional")
    await queue.get_by_label("Candidate note").select_option("yes")
    await queue.get_by_label("Country code", exact=False).fill("NG")
    await queue.get_by_role("checkbox").check()
    await queue.get_by_text("Confirm decision").click()
    job_url = await queue.get_by_text("View job", exact=True).get_attribute("href")
    company_url = await queue.get_by_text("Company careers", exact=True).get_attribute(
        "href"
    )
    portal = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "scripts/serve_careers.py")
    )["app"]
    portal.state.sessions = account[2]
    codes = []

    async def deliver(email, code):
        codes.append(code.get_secret_value())

    portal.state.send_code = deliver
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=portal)) as public:

        async def visit(route):
            req = route.request
            reply = await public.request(
                req.method,
                req.url,
                headers=await req.all_headers(),
                content=req.post_data_buffer,
            )
            await route.fulfill(
                status=reply.status_code,
                headers=dict(reply.headers),
                body=reply.content,
            )

        await screen.route("http://127.0.0.1:8001/**", visit)
        await screen.goto(company_url)
        await screen.get_by_role("link", name="Python developer", exact=False).click()
        await expect(screen).to_have_url(job_url)
        await expect(
            screen.get_by_role("heading", name="Python developer")
        ).to_be_visible()
        await capture_step("posting", screen.locator("article"))
        markup = await screen.locator(
            "script[type='application/ld+json']"
        ).text_content()
        assert json.loads(markup)["jobLocationType"] == "TELECOMMUTE"
        assert json.loads(markup)["applicantLocationRequirements"]["name"] == "NG"
        assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
        await screen.get_by_text("All openings", exact=False).click()
        await expect(screen).to_have_url(company_url)
        await screen.goto(job_url)
        await screen.get_by_label("Email address").fill("practice@example.com")
        await screen.get_by_text("Send application code", exact=True).click()
        await expect(screen.get_by_label("Application code")).to_be_visible()
        await screen.get_by_label("Application code").fill(codes[-1])
        await screen.get_by_label("Full name").fill("Practice Ada")
        await screen.locator('input[name="cv"]').set_input_files(
            {
                "name": "practice.pdf",
                "mimeType": "application/pdf",
                "buffer": practice_cv,
            }
        )
        await screen.get_by_label("Why are you interested?", exact=False).fill(
            "Building useful tools."
        )
        await screen.get_by_role("checkbox").check()
        await screen.get_by_text("Submit application", exact=True).click()
        await expect(screen.get_by_text("Thank you for applying")).to_be_visible()
        await screen.unroute("http://127.0.0.1:8001/**", visit)
        headers = {"origin": "http://127.0.0.1:8001"}
        email = "practice2@example.com"
        assert (
            await public.post(
                job_url + "/code", headers=headers, files={"email": (None, email)}
            )
        ).status_code == 200
        submission = {
            "email": email,
            "code": codes[-1],
            "name": "Demo Dee",
            "note": "Practice",
            "consent": "yes",
        }
        files = {k: (None, v) for k, v in submission.items()}

        assert (
            await public.post(job_url + "/apply", headers=headers, files=files)
        ).status_code == 200
    from easehr.modules.organisations import applications, recruitment_monitor

    monitor = recruitment_monitor.RecruitmentMonitor(
        recruitment_monitor.MonitorSettings(
            recruitment_companies=frozenset([companies[0]])
        )
    )
    await monitor.scan(
        server.state.service.sessions, applications.tag(applications.key())
    )
    monkeypatch.setattr(server.state, "recruitment", monitor, raising=False)
    await open_company("hr")
    await queue.get_by_text("Open reviews").click()
    centre = screen.get_by_role("region", name="Agent Activity Centre")
    await centre.get_by_text("Open morning briefing").click()
    log = centre.get_by_role("region", name="Recruitment activity")
    await expect(log).to_contain_text("2 awaiting HR")
    await expect(log).not_to_contain_text("Practice Ada")
    await log.get_by_text("Why the agent flagged this").click()
    await expect(
        log.get_by_text("Read the new application", exact=False)
    ).to_be_visible()
    await log.get_by_role("button", name="Go to Recruitment activity").click()
    await expect(queue.get_by_role("heading", name="Vacancy reviews")).to_be_focused()
    dashboard = queue.get_by_role("region", name="Recruitment dashboard")
    await expect(dashboard.locator("dd")).to_have_text(["2", "2", "0", "0"])
    await expect(dashboard).not_to_contain_text("Practice Ada")
    await expect(dashboard).to_contain_text("HR review required")
    await capture_step("triage", dashboard)
    await expect(dashboard).to_contain_text("Read the new application")
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await dashboard.get_by_text("Open vacancy").click()
    await expect(dashboard).to_have_count(0)
    await queue.get_by_text("Review applications").click()
    await expect(queue.get_by_text("Practice Ada")).to_be_visible()
    ada = (
        queue.locator(".policyItem")
        .filter(has=screen.get_by_role("heading", name="Practice Ada"))
        .last
    )
    dee = (
        queue.locator(".policyItem")
        .filter(has=screen.get_by_role("heading", name="Demo Dee"))
        .last
    )
    await expect(dee).to_be_visible()
    await expect(dee.get_by_text("Find CV evidence")).to_have_count(0)
    await expect(dee.get_by_text("Download CV")).to_have_count(0)
    async with screen.expect_download() as downloading:
        await ada.get_by_text("Download CV").click()
    downloaded = await downloading.value
    assert downloaded.suggested_filename == "candidate-cv.pdf"
    assert (await downloaded.path()).read_bytes() == practice_cv
    await downloaded.delete()
    await ada.get_by_text("Find CV evidence").click()
    evidence = queue.get_by_role("region", name="CV evidence")
    await expect(evidence).to_contain_text(
        "Built inventory tools with Python.", timeout=15000
    )
    await expect(evidence).not_to_contain_text("Interview notes")
    await evidence.get_by_role("checkbox").check()
    await expect(evidence).to_contain_text("Interview notes")
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await capture_step("evidence", evidence)
    await queue.get_by_text("Hide evidence").click()
    await expect(evidence).to_have_count(0)
    review = queue.get_by_role("region", name="Review for Practice Ada")
    await review.get_by_text("Start review").click()
    await review.get_by_label("Private review note").fill(
        "Ask about the inventory project."
    )
    await review.get_by_text("Save review").click()
    await review.get_by_text("Draft invitation").click()
    invitation = review.get_by_label("Interview invitation")
    assert "Python developer" in await invitation.input_value()
    await invitation.fill("Please share your availability for an interview.")
    await review.get_by_text("Save invitation draft").click()
    approve = review.get_by_role("button", name="Approve interview")
    await expect(approve).to_be_disabled()
    await monitor.scan(
        server.state.service.sessions, applications.tag(applications.key())
    )
    await centre.get_by_text("Refresh briefing").click()
    await expect(log).to_contain_text("1 awaiting invitation approval")
    await expect(log).to_contain_text("Review saved")
    await capture_step("approval", log)
    await review.get_by_role("checkbox").check()
    await approve.click()
    await expect(review).to_contain_text("No invitation has been sent.")
    await capture_step("invitation", review)
    await centre.get_by_text("Refresh briefing").click()
    await expect(log).to_contain_text("Invitation approved")
    await expect(log).to_contain_text("0 awaiting invitation approval")
    await centre.get_by_text("Hide briefing").click()
    await expect(log).to_have_count(0)
    captured = []

    async def capture(recipient, body):
        captured.append((recipient, body))
        return "accepted" if len(captured) == 2 else "failed"

    monkeypatch.setattr(server.state, "interview_sender", capture, raising=False)
    send = review.get_by_role("button", name="Send to Mailpit")
    await expect(send).to_be_disabled()
    await review.get_by_role("checkbox").check()
    await send.click()
    retry = review.get_by_role("button", name="Retry in Mailpit")
    await expect(retry).to_be_disabled()
    await review.get_by_role("checkbox").check()
    await retry.click()
    await expect(review).to_contain_text("Accepted by Mailpit")
    assert len(captured) == 2 and all(
        address == "practice@example.com"
        and body.startswith("Please share your availability for an interview.")
        for address, body in captured
    )
    code = captured[-1][1].splitlines()[-1]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=portal)) as public:
        page = await screen.context.browser.new_page()
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.route("http://127.0.0.1:8001/**", visit)
        await page.goto("http://127.0.0.1:8001/interviews")
        await page.get_by_label("Interview code").fill(code)
        await page.get_by_label("Time zone").select_option("Africa/Lagos")
        for days, label in [(2, "First choice"), (3, "Second choice")]:
            await page.get_by_label(label).fill(
                (datetime.now(UTC) + timedelta(days=days)).strftime("%Y-%m-%dT12:00")
            )
        assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        await page.get_by_text("Accept and propose times").click()
        await expect(page.get_by_text("Waiting for HR confirmation")).to_be_visible()
        await page.close()
    await expect(send).to_have_count(0)
    await expect(retry).to_have_count(0)
    await queue.get_by_text("Refresh applications").click()
    await expect(review).to_contain_text("Interview approved")
    confirm = review.get_by_text("Confirm interview time")
    await expect(confirm).to_be_disabled()
    await monitor.scan(
        server.state.service.sessions, applications.tag(applications.key())
    )
    await centre.get_by_text("Open morning briefing").click()
    await expect(log).to_contain_text("Times proposed")
    await review.get_by_role("radio").first.check()
    await capture_step("times", review.locator(".interviewTimes"))
    await confirm.click()
    await expect(review).to_contain_text("Interview confirmed")
    await expect(review).to_contain_text("Mailpit updates")
    await centre.get_by_text("Refresh briefing").click()
    await expect(log).to_contain_text("Time confirmed")
    await expect(log).not_to_contain_text("practice@example.com")
    await capture_step("outcome", log)
    await centre.get_by_text("Hide briefing").click()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=portal)) as public:
        page = await screen.context.browser.new_page(
            viewport={"width": 390, "height": 844}
        )
        await page.route("http://127.0.0.1:8001/**", visit)
        await page.goto("http://127.0.0.1:8001/interviews")
        await page.get_by_label("Interview code").fill(code)
        await page.get_by_text("Check status").click()
        await expect(
            page.get_by_role("heading", name="Interview confirmed")
        ).to_be_visible()
        await expect(page.locator("main")).to_contain_text("Africa/Lagos")
        await expect(page.locator("main")).not_to_contain_text(code)
        await capture_step("confirmed", page.locator("main"))
        await page.close()
    await review.get_by_text("Reschedule interview").click()
    await review.get_by_text("Go back").click()
    await review.get_by_text("Reschedule interview").click()
    await review.get_by_text("Confirm new request").click()
    await expect(review).to_contain_text("Waiting for the candidate")
    await review.get_by_text("Cancel interview", exact=True).click()
    await review.get_by_text("Confirm cancellation").click()
    await expect(review).to_contain_text("Interview cancelled")
    await review.get_by_text("Review history").click()
    await expect(review.get_by_role("list")).to_contain_text("Interview draft")
    await review.get_by_text("Delivery history").click()
    await expect(review).to_contain_text("Send failed")
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await screen.set_viewport_size({"width": 1280, "height": 900})
    await screen.emulate_media(color_scheme="light")
    await queue.get_by_text("Hide applications").click()
    await expect(queue.get_by_text("Practice Ada")).to_have_count(0)
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await screen.get_by_role("button", name="All companies").click()
    await expect(panel).to_have_count(0)
    await screen.get_by_role("button", name="Green Farm", exact=False).click()
    await expect(panel.get_by_label("Job brief")).to_have_value("")
    await expect(panel.get_by_role("article")).to_have_count(0)
    await finish(screen.context.browser)


async def test_file_access_dashboard(screen, workforce, account, companies):
    await screen.context.add_cookies(
        [
            {
                "name": COOKIE,
                "value": workforce[-1]["owner"],
                "url": "https://localhost/",
                "secure": True,
                "httpOnly": True,
                "sameSite": "Strict",
            }
        ]
    )
    await screen.set_viewport_size({"width": 390, "height": 844})
    await screen.emulate_media(color_scheme="dark")
    panel = screen.get_by_role("region", name="File permissions")

    async def open_rules():
        await screen.goto(ORIGIN + "/companies")
        await screen.get_by_role("button", name="Green Farm", exact=False).click()
        await panel.get_by_role("button", name="Review file permissions").click()

    try:
        await open_rules()
        policies = panel.get_by_label("Company policies", exact=True)
        search = panel.get_by_label(
            "Allow keyword and local semantic search", exact=False
        )
        await expect(search).to_have_count(0)
        await policies.check()
        monitor = panel.get_by_label("Let the local supervisor", exact=False)
        await monitor.check()
        await search.check()
        await policies.uncheck()
        await expect(search).to_have_count(0)
        await policies.check()
        await expect(monitor).not_to_be_checked()
        await monitor.check()
        await expect(search).not_to_be_checked()
        await panel.get_by_label("Private profile photos").check()
        await panel.get_by_role("button", name="Save file permissions").click()
        await expect(panel.get_by_text("File permissions saved.")).to_be_visible()
        await open_rules()
        await expect(policies).to_be_checked()
        await expect(monitor).to_be_checked()
        await expect(search).not_to_be_checked()
        await expect(panel.get_by_label("Private profile photos")).to_be_checked()
        assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    finally:
        async with account[1].begin() as db:
            await db.execute(
                text("DELETE FROM file_rules WHERE organisation_id=:org"),
                {"org": companies[0]},
            )


@pytest.fixture
async def mobile_library(screen, server, policy_library, workforce, monkeypatch):
    _, enable, key = policy_library
    await enable()
    monkeypatch.setattr(server.state, "document_key", key, raising=False)
    await screen.set_viewport_size({"width": 390, "height": 844})
    await screen.emulate_media(color_scheme="dark")
    panel = screen.get_by_role("region", name="Policy library")

    async def open_as(role):
        await screen.context.add_cookies(
            [
                {
                    "name": COOKIE,
                    "value": workforce[-1][role],
                    "url": "https://localhost/",
                    "secure": True,
                    "httpOnly": True,
                    "sameSite": "Strict",
                }
            ]
        )
        await screen.goto(ORIGIN + "/companies")
        await screen.get_by_role("button", name="Green Farm", exact=False).click()
        await panel.get_by_role("button", name="Open policy library").click()

    return panel, open_as


async def test_policy_library_mobile(screen, mobile_library):
    panel, open_as = mobile_library
    await open_as("hr")
    await panel.get_by_text("New policy").click()
    await panel.get_by_label("Policy title").fill("Garden gates")
    await panel.get_by_label("Policy text").fill("Close the gate before leaving.")
    await panel.get_by_text("Submit for review").click()
    await expect(panel.get_by_text("Awaiting review")).to_be_visible()
    await open_as("self")
    await expect(panel.get_by_text("No current policies.")).to_be_visible()
    await open_as("owner")
    await panel.get_by_text("View versions").click()
    await panel.get_by_text("Approve for everyone", exact=True).click()
    await panel.get_by_text("Confirm approve for everyone", exact=True).click()
    await expect(panel.get_by_text("Current", exact=True)).to_be_visible()
    await open_as("self")
    await expect(panel.get_by_text("Close the gate before leaving.")).to_be_visible()
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await open_as("hr")
    await panel.get_by_text("View versions").click()
    await panel.get_by_text("Draft next version").click()
    await panel.get_by_label("Policy text").fill("Keep the gate locked.")
    await panel.get_by_label("Start date (UTC)").fill("2099-01-01")
    await panel.get_by_label("Expiry date (UTC)").fill("2099-01-01")
    await panel.get_by_text("Submit for review").click()
    await expect(
        panel.get_by_text("Choose an expiry date", exact=False)
    ).to_be_visible()
    await expect(panel.get_by_label("Policy text")).to_have_value(
        "Keep the gate locked."
    )
    await panel.get_by_label("Expiry date (UTC)").fill("2099-02-01")
    await panel.get_by_text("Submit for review").click()
    await expect(panel.get_by_text("Awaiting review")).to_be_visible()
    await open_as("owner")
    await panel.get_by_text("View versions").click()
    await panel.get_by_text("Review impact", exact=True).click()
    report = panel.get_by_role("region", name="Policy impact")
    await expect(report.locator("del")).to_have_text("Close the gate before leaving.")
    await expect(report.locator("ins")).to_have_text("Keep the gate locked.")
    await expect(report).to_contain_text("2099-02-01")
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await panel.get_by_text("Approve for everyone", exact=True).click()
    await panel.get_by_text("Confirm approve for everyone", exact=True).click()
    await expect(panel.get_by_text("Scheduled", exact=True)).to_be_visible()
    await panel.get_by_text("Cancel schedule", exact=True).click()
    await panel.get_by_text("Confirm cancel schedule", exact=True).click()
    await expect(panel.get_by_text("Schedule cancelled", exact=True)).to_be_visible()


async def test_policy_eligibility_mobile(screen, mobile_library, companies):
    panel, open_as = mobile_library
    await open_as("hr")
    await panel.get_by_text("Employee policy details").click()
    await panel.get_by_label("Choose employee").select_option(str(companies[3]))
    await panel.get_by_label("Country code").fill("NG")
    await panel.get_by_label("Work arrangement").select_option("remote")
    await panel.get_by_text("Save policy details").click()
    await expect(
        panel.get_by_text("Policy details saved.", exact=False)
    ).to_be_visible()
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await panel.get_by_text("New policy").click()
    await panel.get_by_label("Policy title").fill("Home office")
    await panel.get_by_label("Policy text").fill("Lock your screen.")
    await panel.get_by_label("Country code").fill("NG")
    await panel.get_by_label("Work arrangement").select_option("remote")
    await panel.get_by_text("Submit for review").click()
    await expect(panel.get_by_text("Awaiting review")).to_be_visible()
    await open_as("owner")
    await (
        panel.locator("article")
        .filter(has_text="Home office")
        .get_by_text("View versions")
        .click()
    )
    await panel.get_by_text("Approve for matching readers", exact=True).click()
    await panel.get_by_text("Confirm approve for matching readers", exact=True).click()
    await expect(panel.get_by_text("Current", exact=True)).to_be_visible()
    await open_as("self")
    await expect(panel.get_by_text("Lock your screen.")).to_be_visible()


async def test_policy_library_review_mobile(screen, mobile_library, policy_library):
    panel, open_as = mobile_library
    call, _, _ = policy_library
    await open_as("owner")
    await panel.get_by_text("Change approval route").click()
    await panel.get_by_label("Required reviewers").select_option("security")
    await panel.get_by_text("Save approval route").click()
    await expect(panel.get_by_text("Approval route saved.")).to_be_visible()
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    response = await call(
        "hr",
        "submit",
        version=1,
        content={"title": "Security review", "body": "Keep the gate shut."},
    )
    assert response.status_code == 200
    await open_as("security")
    await panel.get_by_text("Review pending policies").click()
    await panel.get_by_text("Send to Root Owner", exact=True).click()
    await panel.get_by_text("Confirm send to root owner", exact=True).click()
    await expect(
        panel.get_by_text("Sent to the Root Owner.", exact=False)
    ).to_be_visible()
    await open_as("owner")
    await panel.get_by_text("View versions").click()
    await expect(
        panel.get_by_text("Security review completed", exact=False)
    ).to_be_visible()
    await panel.get_by_text("Approve for everyone", exact=True).click()
    await panel.get_by_text("Confirm approve for everyone", exact=True).click()
    await expect(panel.get_by_text("Current", exact=True)).to_be_visible()


async def test_policy_library_emergency_mobile(screen, mobile_library, policy_library):
    from datetime import UTC, datetime, timedelta

    panel, open_as = mobile_library
    call, _, _ = policy_library
    assert (
        await call("owner", "workflow", route="urgent", version=0)
    ).status_code == 200
    expiry = (datetime.now(UTC).date() + timedelta(days=2)).isoformat()
    response = await call(
        "hr",
        "submit",
        version=1,
        expires_on=expiry,
        content={"title": "Gate closure", "body": "Use the side entrance."},
    )
    assert response.status_code == 200
    await open_as("owner")
    await panel.get_by_text("View versions").click()
    await panel.get_by_text("Approve emergency notice", exact=True).click()
    await panel.get_by_label("Emergency reason").select_option("safety")
    await panel.get_by_label("Incident reference").fill("INC-102")
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await panel.get_by_text("Confirm emergency approval", exact=True).click()
    await expect(
        panel.get_by_text("Emergency approval · safety · INC-102")
    ).to_be_visible()
    await open_as("self")
    await expect(panel.get_by_text("Use the side entrance.")).to_be_visible()
    await expect(panel.get_by_text("INC-102", exact=False)).to_have_count(0)


async def test_policy_library_receipt_mobile(screen, mobile_library, policy_library):
    panel, open_as = mobile_library
    call, _, _ = policy_library
    item = (
        await call(
            "hr",
            "submit",
            version=1,
            content={"title": "Garden", "body": "Use the gate."},
        )
    ).json()["items"][0]
    assert (
        await call(
            "owner",
            "approve",
            **{k: item[k] for k in ("policy_id", "file_id", "version")},
        )
    ).status_code == 200
    await open_as("self")
    await expect(
        panel.get_by_text("1 policy needs your acknowledgement")
    ).to_be_visible()
    await panel.get_by_text("Acknowledge version 1").click()
    await panel.get_by_text("Later", exact=True).click()
    await panel.get_by_text("Acknowledge version 1").click()
    await panel.get_by_text("Confirm acknowledgement").click()
    await expect(
        panel.get_by_text("Acknowledgement saved for this version.")
    ).to_be_visible()
    await open_as("hr")
    await panel.get_by_text("View acknowledgements").click()
    await expect(panel.get_by_text("Acknowledged ·", exact=False)).to_be_visible()
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")


async def test_policy_library_search_mobile(screen, mobile_library, policy_library):
    panel, open_as = mobile_library
    call, _, _ = policy_library
    row = (
        await call(
            "hr",
            "submit",
            version=1,
            content={"title": "Garden", "body": "Use the garden gate."},
        )
    ).json()["items"][0]
    ref = {k: row[k] for k in ("file_id", "version", "policy_id")}
    assert (await call("owner", "approve", **ref)).status_code == 200
    await open_as("self")
    await panel.get_by_text("Search policies", exact=True).click()
    await panel.get_by_label("Policy keywords").fill("gate")
    await panel.get_by_text("Find passages").click()
    await expect(panel.get_by_text("Version 1 · Line 1", exact=False)).to_be_visible()
    await panel.get_by_text("Open source", exact=True).click()
    await expect(panel.locator("mark")).to_have_text("Use the garden gate.")
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await panel.get_by_text("Back to results").click()
    await expect(panel.get_by_text("Open source", exact=True)).to_be_visible()
    assert (await call("owner", "withdraw", **ref)).status_code == 200
    await panel.get_by_text("Open source", exact=True).click()
    await expect(
        panel.get_by_text("Search or source unavailable", exact=False)
    ).to_be_visible()
    await expect(panel.get_by_text("Use the garden gate.")).to_have_count(0)


async def test_policy_vectors_mobile(
    mobile_library, policy_library, monkeypatch, tmp_path
):
    import json

    from easehr.modules.organisations import embeddings

    monkeypatch.setattr(embeddings, "DIRECTORY", tmp_path)
    monkeypatch.setattr(
        embeddings, "encode", lambda texts: [json.dumps([1] + [0] * 255)] * len(texts)
    )
    panel, open_as = mobile_library
    call, _, _ = policy_library
    row = (
        await call(
            "hr",
            "submit",
            version=1,
            content={"title": "Annual leave", "body": "Twenty days."},
        )
    ).json()["items"][0]
    assert (
        await call(
            "owner",
            "approve",
            **{k: row[k] for k in ("policy_id", "version", "file_id")},
        )
    ).status_code == 200
    await open_as("self")
    await panel.get_by_text("Search policies", exact=True).click()
    await panel.get_by_label("Search by meaning").check()
    await panel.get_by_label("Policy question").fill("vacation")
    await panel.get_by_text("Find passages").click()
    await panel.get_by_text("Open source", exact=True).click()
    await expect(panel.locator("mark")).to_have_text("Twenty days.")


async def test_policy_answers_mobile(
    mobile_library, policy_library, policy_provider, schedule_api, screen
):
    panel, open_as = mobile_library
    call, _, _ = policy_library
    assert (
        await schedule_api(
            "owner",
            "configure",
            "file-access",
            version=1,
            policies=True,
            policy_search=True,
            policy_ai=True,
            cvs=False,
            photos=False,
            directory_photos=False,
        )
    ).status_code == 200
    item = (
        await call(
            "hr",
            "submit",
            version=1,
            content={"title": "Gate", "body": "Close the garden gate."},
        )
    ).json()["items"][0]
    assert (
        await call(
            "owner",
            "approve",
            **{k: item[k] for k in ("file_id", "policy_id", "version")},
        )
    ).status_code == 200
    await open_as("self")
    await panel.get_by_text("Search policies", exact=True).click()
    await panel.get_by_label("Policy keywords").fill("garden")
    await panel.get_by_text("Find passages").click()
    button = panel.get_by_text("Get a cited answer")
    await expect(button).to_be_disabled()
    assert not policy_provider
    await panel.get_by_label("I reviewed this fictional content", exact=False).check()
    await button.click()
    await expect(panel.get_by_text("AI-selected policy answer")).to_be_visible()
    assert len(policy_provider) == 1
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")
    await panel.get_by_text("Open source", exact=True).click()
    await expect(panel.locator("mark")).to_have_text("Close the garden gate.")


async def test_policy_supervisor_mobile(
    mobile_library, policy_library, account, schedule_api, screen
):
    from easehr.modules.organisations.supervisor import route_policy

    panel, open_as = mobile_library
    call, _, _ = policy_library
    assert (
        await schedule_api(
            "owner",
            "configure",
            "file-access",
            version=1,
            policies=True,
            policy_monitor=True,
            policy_search=False,
            cvs=False,
            photos=False,
            directory_photos=False,
        )
    ).status_code == 200
    assert (
        await call(
            "hr",
            "submit",
            version=1,
            content={"title": "Garden", "body": "Close the gate."},
        )
    ).status_code == 200
    await open_as("owner")
    await expect(
        panel.get_by_text("Awaiting a local worker", exact=False)
    ).to_be_visible()
    centre = screen.get_by_role("region", name="Agent Activity Centre")
    await centre.get_by_text("Open morning briefing").click()
    await expect(centre).to_contain_text("1 awaiting a worker check")
    await expect(centre).not_to_contain_text("Garden")
    assert await route_policy(account[2])
    await centre.get_by_text("Refresh briefing").click()
    await expect(centre).to_contain_text("1 for Root Owner review")
    await centre.get_by_role("button", name="Go to Policy recommendations").click()
    await expect(panel.get_by_role("heading", name="Policy library")).to_be_focused()
    await centre.get_by_text("Hide briefing").click()
    await expect(centre).not_to_contain_text("Root Owner review")
    await panel.get_by_text("Refresh policies").click()
    await expect(
        panel.get_by_text("The Root Owner should check", exact=False)
    ).to_be_visible()
    await panel.get_by_text("View versions").click()
    await panel.get_by_text("Review impact", exact=True).click()
    await expect(panel.get_by_role("region", name="Policy impact")).to_be_visible()
    assert await screen.evaluate("document.documentElement.scrollWidth<=innerWidth")


async def test_vacancy_manual_review(
    screen, workforce, vacancy_review, server, monkeypatch
):
    from datetime import UTC, datetime, timedelta

    monkeypatch.delenv("EASEHR_GEMINI_API_KEY", raising=False)
    call, key = vacancy_review
    monkeypatch.setattr(server.state, "document_key", key, raising=False)
    await screen.context.add_cookies(
        [
            {
                "name": COOKIE,
                "value": workforce[-1]["hr"],
                "url": "https://localhost/",
                "secure": True,
                "httpOnly": True,
                "sameSite": "Strict",
            }
        ]
    )
    await screen.goto(ORIGIN + "/companies")
    await screen.get_by_role("button", name="Green Farm", exact=False).click()
    queue = screen.get_by_role("region", name="Vacancy reviews")
    await queue.get_by_role("button", name="Write a vacancy").click()
    await queue.get_by_label("Job title").fill("Farm supervisor")
    await queue.get_by_label("Role summary").fill("Support our farm team.")
    await queue.get_by_label("Work location", exact=False).fill("Kano")
    await queue.get_by_label("Engagement type").select_option("fixed")
    await queue.get_by_label("Work arrangement").select_option("onsite")
    await queue.get_by_label("Closing date", exact=False).fill(
        str(datetime.now(UTC).date() + timedelta(days=30))
    )
    await queue.get_by_label("Responsibilities").fill("Plan shifts.\nKeep records.")
    await queue.get_by_role("checkbox").check()
    await queue.get_by_text("Submit vacancy").click()
    await expect(queue.get_by_text("Awaiting approval", exact=True)).to_be_visible()
    row = (await call("owner")).json()["items"][0]
    assert row["content"]["responsibilities"] == ["Plan shifts.", "Keep records."]
    ref = {k: row[k] for k in ("vacancy_id", "receipt", "version")}
    assert (await call("owner", "return", reason="criteria", **ref)).status_code == 200
    await queue.get_by_text("All vacancies").click()
    await queue.get_by_text("Review versions").click()
    await queue.get_by_text("Revise vacancy").click()
    await expect(queue.get_by_label("Job title")).to_have_value("Farm supervisor")
    await queue.get_by_label("Requirements (optional)").fill(
        "Shift planning experience."
    )
    await queue.get_by_role("checkbox").check()
    await queue.get_by_text("Submit vacancy").click()
    await expect(queue.get_by_text("Awaiting approval", exact=True)).to_be_visible()
    await expect(queue.get_by_role("article")).to_have_count(2)
    assert (await call("owner")).json()["items"][0]["version"] == 2


async def test_replace_codes(server, mfa, setup_key, account):
    from easehr.modules.authentication.sessions import issue

    service, uid, password, events = mfa
    server.state.service = service
    async with service.sessions.begin() as db:
        token = (await issue(db, uid, "totp", "", "")).secret.get_secret_value()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server),
        base_url=ORIGIN,
        headers={"origin": ORIGIN, "cookie": f"{COOKIE}={token}"},
    ) as api:
        sid = (await api.post(BASE + "sessions", json={})).json()["sessions"][0]["id"]
        data = {
            "session": sid,
            "password": password.get_secret_value(),
            "code": setup_key[0].code.get_secret_value(),
        }
        url = BASE + "codes/replace"
        assert (
            await api.post(url, json={**data, "session": str(uuid4())})
        ).status_code == 403
        assert (
            await api.post(url, json={**data, "password": "wrong"})
        ).status_code == 403
        response = await api.post(url, json=data)
        assert response.status_code == 200
        assert len(set(response.json()["backups"])) == 10
        assert events[-1] == "codes_replaced"
        assert (await api.post(BASE + "sessions", json={})).status_code == 401
        assert (await api.post(url, json=data)).status_code == 403
        assert await service.begin(uid, password, setup_key[1]) is None


@pytest.mark.parametrize("route", ["keys/finish", "login/finish"])
async def test_passkey_finish_rejects_missing_proof(server, mfa, route):
    """Both account routes must reach passkey verification without a vacancy request."""
    server.state.service = mfa[0]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server), base_url=ORIGIN
    ) as api:
        reply = await api.post(BASE + route, json={}, headers={"origin": ORIGIN})
        assert reply.status_code == 400
        assert "set-cookie" not in reply.headers


@pytest.mark.parametrize("method", ["security-key", "passkey"])
async def test_founder_key_signup(screen, server, account, method):
    page = screen
    dev = await page.context.new_cdp_session(page)
    await dev.send("WebAuthn.enable")
    await add_key(dev)
    email = f"{uuid4()}@gmail.com"
    password = secrets.token_urlsafe(24)
    inbox = []

    async def send(address, action, code, details):
        assert address == email and action == "signup"
        inbox.append(code)

    server.state.onboard = send
    try:
        await page.get_by_text("Create a company account", exact=True).click()
        await page.fill("#email", email)
        await page.click("form .primary")
        await page.select_option("#factor", method)
        await page.fill("#code", inbox[0].get_secret_value())
        await page.fill("#password", password)
        await page.click("form .primary")
        await page.get_by_text("Register key", exact=True).click()
        await page.get_by_text("Verify key", exact=True).wait_for()
        async with account[1].begin() as db:
            assert not await db.scalar(
                text("SELECT id FROM users WHERE email=:email"), {"email": email}
            )
        await page.get_by_text("Verify key", exact=True).click()
        await page.wait_for_selector("#email")
        assert not await page.context.cookies()
        await page.fill("#email", email)
        await page.fill("#password", password)
        await page.click("form .primary")
        await page.get_by_text("Verify key", exact=True).wait_for()
        assert not await page.context.cookies()
        await page.get_by_text("Verify key", exact=True).click()
        await check_session(page, owner=True)
    finally:
        async with account[1].begin() as db:
            await db.execute(
                text("DELETE FROM signups WHERE email=:email"), {"email": email}
            )
            await db.execute(
                text(
                    "DELETE FROM password_credentials WHERE user_id IN (SELECT id FROM users WHERE email=:email)"
                ),
                {"email": email},
            )
            await db.execute(
                text("DELETE FROM users WHERE email=:email"), {"email": email}
            )
