"""Run the exported site against the real test database without an open port."""

import os
import re
import runpy
import shutil
from pathlib import Path

import httpx
import pytest
from playwright.async_api import async_playwright, expect

from easehr.integrations.email.config import LocalEmailSettings
from easehr.integrations.email.smtp import LocalSmtpTransport
from easehr.modules.authentication.outbox import process_one

ORIGIN = "http://127.0.0.1:8000"
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.skipif(
    os.getenv("EASEHR_TEST_WEB") != "1", reason="requires npm run build"
)
@pytest.mark.anyio
async def test_browser_verification(account, clean_env):
    uid, _, sessions, worker = account
    app = runpy.run_path(str(ROOT / "scripts/serve_web.py"))["app"]
    app.state.session_factory = sessions
    transport = httpx.ASGITransport(app=app)
    email = f"{uid}@example.com"
    posts = []
    errors = []
    async with (
        httpx.AsyncClient(transport=transport, base_url=ORIGIN) as client,
        async_playwright() as runner,
    ):

        async def bridge(route):
            req = route.request
            assert req.url.startswith(ORIGIN + "/")
            if req.method == "POST":
                posts.append(req.url)
            reply = await client.request(
                req.method, req.url, headers=req.headers, content=req.post_data_buffer
            )
            await route.fulfill(
                status=reply.status_code,
                headers=dict(reply.headers),
                body=reply.content,
            )

        url = "/api/v1/auth/email-verification/request"
        assert (
            await client.post(url, headers={"origin": "https://other.example"})
        ).status_code == 403
        browser = await runner.chromium.launch(
            executable_path=shutil.which("google-chrome") or shutil.which("chromium")
        )
        page = await browser.new_page(viewport={"width": 1280, "height": 820})
        page.set_default_timeout(8000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        await page.route("**/*", bridge)
        await page.goto(ORIGIN)
        await page.get_by_label("Work email").fill(email)
        await page.get_by_text("Send verification link").click()
        await expect(page.locator("h1")).to_have_text("Check your inbox")
        sender = LocalSmtpTransport(
            LocalEmailSettings(
                smtp_port=int(os.environ["EASEHR_TEST_MAILPIT_PORT"]),
                verification_url=ORIGIN + "/",
            )
        )
        assert await process_one(worker, sender) == "sent"
        async with httpx.AsyncClient(
            base_url=os.environ["EASEHR_TEST_MAILPIT_URL"], trust_env=False
        ) as inbox:
            items = (await inbox.get("/api/v1/messages")).json()["messages"]
            item = next(m for m in items if m["To"][0]["Address"] == email)
            body = (await inbox.get("/api/v1/message/" + item["ID"])).json()["Text"]
        await page.set_viewport_size({"width": 360, "height": 740})
        await page.emulate_media(color_scheme="dark")
        await page.goto("about:blank")
        await page.goto(re.search(r"http://\S+", body).group())
        await expect(page.locator("h1")).to_have_text("Confirm your email")
        assert page.url == ORIGIN + "/"
        assert posts == [ORIGIN + url]
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        await page.get_by_role("button", name="Switch to light mode").click()
        await page.get_by_role("button", name="Confirm email").click()
        await expect(page.locator("h1")).to_have_text("Email verified")
        assert len(posts) == 2
        assert not errors
        await browser.close()


@pytest.mark.skipif(
    os.getenv("EASEHR_TEST_WEB") != "1", reason="requires npm run build"
)
@pytest.mark.anyio
async def test_preview_is_local_and_resets(clean_env):
    app = runpy.run_path(str(ROOT / "scripts/serve_web.py"))["app"]
    errors = []
    async with (
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN
        ) as client,
        async_playwright() as runner,
    ):

        async def static_only(route):
            req = route.request
            if req.method != "GET" or not (
                req.url in {ORIGIN + "/preview", ORIGIN + "/icon.svg"}
                or req.url.startswith(ORIGIN + "/_next/static/")
            ):
                errors.append("unexpected network access")
                await route.abort()
                return
            reply = await client.get(req.url)
            await route.fulfill(
                status=reply.status_code,
                headers=dict(reply.headers),
                body=reply.content,
            )

        assert (
            await client.get("/preview", headers={"host": "example.com"})
        ).status_code == 400
        response = await client.get("/preview")
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
        browser = await runner.chromium.launch(
            executable_path=shutil.which("google-chrome") or shutil.which("chromium")
        )
        page = await browser.new_page(viewport={"width": 1280, "height": 850})
        page.set_default_timeout(7000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        await page.route("**/*", static_only)
        await page.goto(ORIGIN + "/preview")
        await page.get_by_label("Next week").click()
        await expect(page.get_by_role("img")).to_have_attribute(
            "aria-label", re.compile("June 22")
        )
        await page.get_by_label("Previous week").click()
        await page.get_by_text("Pending review").click()
        await expect(page.locator("tbody tr")).to_have_count(3)
        await page.get_by_label("Search people").fill("ada")
        await expect(page.locator("tbody tr")).to_have_count(1)
        await page.set_viewport_size({"width": 360, "height": 760})
        await page.emulate_media(color_scheme="dark")
        await page.get_by_text("Review", exact=True).click()
        await page.get_by_role("button", name="Approve", exact=True).click()
        await expect(page.get_by_role("status")).to_have_text("Demo request approved.")
        await page.get_by_text("New request").click()
        await page.get_by_label("Start date").fill("2026-06-23")
        await page.get_by_label("End date").fill("2026-06-24")
        await page.get_by_text("Create demo request").click()
        await expect(page.get_by_role("dialog").get_by_role("alert")).to_contain_text(
            "already"
        )
        await page.get_by_label("Start date").fill("2026-06-24")
        await page.get_by_text("Create demo request").click()
        await expect(page.locator("tbody tr")).to_have_count(13)
        await page.get_by_text("New request").click()
        await page.keyboard.press("Escape")
        await expect(page.get_by_role("dialog")).to_have_count(0)
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        await page.reload()
        await page.get_by_text("Pending review").click()
        await expect(page.locator("tbody tr")).to_have_count(3)
        await expect(page.locator("tbody")).to_contain_text("Ada Okafor")
        assert not errors
        await browser.close()
